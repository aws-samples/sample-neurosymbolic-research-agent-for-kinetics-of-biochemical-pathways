import os, json, subprocess, sys, re, time, uuid
from pathlib import Path
from typing import List, Tuple, Optional
from utils import (
    load_prompt, load_yaml, strip, extract_result_block,
    encode_image, load_example_code, run_python_code, yaml_dump,
    plot_files_2_content_blocks, add_plot_files, markdown_2_html,
    invoke_model, generate_stub_request_body, load_image,
    save_image_to_s3, shorten_long_strs, print_multiline,
    extract_markdown_images, add_user_mesg, add_content_blocks,
    encode_image_from_URL
)

import boto3
import markdown
from IPython.display import display, HTML
from strands import Agent
from strands.tools.mcp import MCPClient
from strands.hooks.events import BeforeToolCallEvent, AfterToolCallEvent
from strands.handlers.callback_handler import PrintingCallbackHandler
from mcp import stdio_client, StdioServerParameters

model_id = "global.anthropic.claude-opus-4-6-v1"
RUNS_DIR: Path = Path(__file__).resolve().parent / "runs"
BUCKET = "sgh-copasi"
# Base URL for serving plots — set per-run in __init__
PLOTS_BASE_URL_TEMPLATE = os.environ.get("PLOTS_BASE_URL", "http://localhost:8000/runs/{run_id}/plots/")
CLOUDFRONT_BASE = "https://d3av6g8ag5yn2z.cloudfront.net/"  # fallback for S3 uploads
CREATE_CF_DIST = False

# Create MCP client with stdio transport
linkinator_mcp_client = MCPClient(lambda: stdio_client(
    StdioServerParameters(
        command="npx",
        args=["linkinator-mcp"]
    )
))

curated_models = load_yaml(Path.cwd() / "curated-models.yaml")
print(f"curated_models: {curated_models.keys()}")
analysis_types = load_yaml(Path.cwd() / "analysis-types.yaml")
print(f"analysis_types: {analysis_types.keys()}")

def extract_plot_files(stdout: str) -> List[Path]:
    """ Return a list of local file paths. """
    pattern = r"Plot generated: (.+?)$"
    return [
        Path(match.group(1))
        for match in re.finditer(pattern, stdout, re.MULTILINE)
        if match
    ]


def make_images_self_contained(markdown_text: str, run_id: str) -> str:
    plots_base = PLOTS_BASE_URL_TEMPLATE.format(run_id=run_id)
    print(f"make_images_self_contained cwd: {Path.cwd()} run_id: {run_id}")
    pattern = r'!\[([^\]]*)\]\((.+)\.png\)'
    matches = list(re.finditer(pattern, markdown_text, re.IGNORECASE))
    print(f"Found {len(matches)} internal images")
    for m in sorted(matches, key=lambda m: m.span()[0], reverse=True):
        start, finish = m.span()
        alt_text, URL = m.groups()
        print(f"alt_text: {alt_text} URL: {URL}")
        try:
            rel_path = f"plots/{URL}.png" if not URL.startswith("plots/") else f"{URL}.png"
            cloudfront_key = rel_path.split("/")[-1]
            print(f"rel path: {rel_path} cloudfront_key {cloudfront_key}")
            new_link = f"![{alt_text}]({plots_base}{cloudfront_key})"
            markdown_text = (markdown_text[:start] +
                             new_link +
                             markdown_text[finish:])
        except Exception as ex:
            print(f"Caught: {ex}")
    return markdown_text

markdown_text = """
Some text here
![Sensitivity Bar Chart](plots/4dfa74d9-88e2-4fa9-9dcb-e8ef4e584cd6.png)
More text
![Another Chart](plots/45d5dbb2-6669-424a-a530-6ab419b9ec08.png)
Even more content
"""
run_id = "6de943b6-b8aa-4f1f-8dd8-42b2ecbc7d15"
print(make_images_self_contained(markdown_text, run_id))

class ReportGenerator:
    """
    Keeps context required to, for e.g., persist artifacts easily
    """

    def __init__(self, question: str):
        self._question = question
        self._run_id = str(uuid.uuid4())
        self._run_dir: Path = RUNS_DIR / self._run_id
        self._run_dir.mkdir(parents=True, exist_ok=True)
        print(f"run dir: {str(self._run_dir)}")
        (self._run_dir / "plots").mkdir(parents=True, exist_ok=True)
        self._next_artifact_num: int = 0
        self._plots_base_url = PLOTS_BASE_URL_TEMPLATE.format(run_id=self._run_id)

    def _persist_artifact(self, key: str, value: str,
                          suffix: str = ".txt") -> Path:
        path = self._run_dir / f"{self._next_artifact_num}_{key}{suffix}"
        path.write_text(value)
        self._next_artifact_num += 1
        return path

    def _create_sandbox(self, task_md: str, code: str = None) -> Path:
        """Create a numbered sandbox directory with TASK.md and optional code file.

        Returns the sandbox directory path.
        """
        sandbox_dir = self._run_dir / f"{self._next_artifact_num}-sandbox"
        sandbox_dir.mkdir(parents=True, exist_ok=True)
        self._next_artifact_num += 1

        # Write the task file
        (sandbox_dir / "TASK.md").write_text(task_md)

        # Write existing code if provided
        if code:
            (sandbox_dir / "simulation.py").write_text(code)

        return sandbox_dir

    def _run_kiro_sandbox(self, sandbox_dir: Path) -> str:
        """Invoke kiro-cli in headless mode on the sandbox directory.

        Reads TASK.md, passes it as the prompt to kiro-cli which writes/updates
        simulation.py in the sandbox directory. Persists stdout/stderr as artifacts.
        """
        task_md = (sandbox_dir / "TASK.md").read_text()
        prompt = (
            f"You are working in {sandbox_dir}. "
            f"Read TASK.md and follow its instructions. "
            f"Write or update simulation.py accordingly. Only modify simulation.py."
        )

        # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
        result = subprocess.run(  # nosemgrep: dangerous-subprocess-use-audit
            ["kiro-cli", "chat", "--no-interactive", "--trust-all-tools", prompt],
            capture_output=True,
            text=True,
            cwd=str(sandbox_dir),
            timeout=300,
            shell=False,
        )

        # Persist kiro-cli stdout and stderr as numbered artifacts
        self._persist_artifact("kiro-cli-stdout", result.stdout or "(empty)")
        self._persist_artifact("kiro-cli-stderr", result.stderr or "(empty)")

        # Also print for the event adapter to capture
        if result.stdout:
            print(f"kiro-cli stdout:\n{result.stdout}")
        if result.stderr:
            print(f"kiro-cli stderr:\n{result.stderr}")

        # Read back the generated/updated code
        sim_path = sandbox_dir / "simulation.py"
        if sim_path.exists():
            return sim_path.read_text()
        else:
            # Fallback: check if kiro wrote to a different file
            py_files = list(sandbox_dir.glob("*.py"))
            if py_files:
                return py_files[0].read_text()
            raise RuntimeError(
                f"kiro-cli did not produce a .py file in {sandbox_dir}. "
                f"stdout: {result.stdout[:500]}, stderr: {result.stderr[:500]}"
            )

    def _choose_model(self, description: str) -> str:
        """
        The result is the biomodels ID
        """
        agent = Agent(
            system_prompt="You are an expert in biochemistry and biological pathways",
            callback_handler=None,
            model=model_id
        )
        prompt = load_prompt("choose_model",
                             description=description,
                             curated_models=json.dumps(curated_models))
        self._persist_artifact("choose-model-prompt", prompt)
        response = agent(prompt, model=model_id)
        response = str(response)
        self._persist_artifact("choose-model-resp", response)
        return extract_result_block(response)

    def _choose_analysis_type(self, ) -> str:
        print(f"analysis_types: {analysis_types.keys()}")
        agent = Agent(
            system_prompt="You are an expert in biochemistry, COPASI, and biological pathways",
            callback_handler=None,
            model=model_id
        )
        prompt = load_prompt("choose_analysis_type",
            question=self._question,
            analysis_types=json.dumps(analysis_types)
        )
        self._persist_artifact("choose-analysis-type-prompt", prompt)
        response = agent(prompt, model=model_id)
        response = str(response)
        self._persist_artifact("choose-analysis-type-resp", response)
        return extract_result_block(str(response))

    def _write_copasi_code(self, biomodels_id: str, analysis_type: str):
        template_path = Path(__file__).resolve().parent / "task-templates" / "write-copasi-code.md"
        task_md = template_path.read_text().format(
            run_dir=self._run_dir,
            question=self._question,
            biomodels_id=biomodels_id,
            analysis_type=analysis_type,
            analysis_type_desc=analysis_types[analysis_type],
            example_code=load_example_code(analysis_type),
        )
        sandbox_dir = self._create_sandbox(task_md)
        self._persist_artifact("write_copasi_code-task", task_md, suffix=".md")
        code = self._run_kiro_sandbox(sandbox_dir)
        self._persist_artifact("write_copasi_code-result", code)
        return code

    def _fix_code(self, code: str, stdout: str, stderr: str,
                  error_mesg: str) -> str:
        agent = Agent(
            system_prompt="You are an expert in Python, biochemistry, COPASI, and biological pathways",
            callback_handler=None,
            model=model_id
        )
        prompt = load_prompt("fix_code", code=code, stdout=stdout, stderr=stderr,
                             error_mesg=error_mesg)
        self._persist_artifact("fix-code-prompt", prompt)
        response = agent(prompt, model=model_id)
        response = str(response)
        self._persist_artifact("fix-code-resp", response)
        new_code = extract_result_block(response)
        self._persist_artifact("fix-code-result", new_code)
        return new_code

    def _run_python_code(self, code: str) -> Tuple[str, str, str]:
        stdout, stderr, error_mesg, duration = run_python_code(code)
        self._persist_artifact("run-python-code", yaml_dump({
            "stdout": stdout,
            "stderr": stderr,
            "duration": duration,
            "error_mesg": error_mesg,
            "code": code}), suffix=".yaml")
        print(f"Python execution took {duration:.2f} secs")
        return stdout, stderr, error_mesg

    def _run_and_maybe_fix_code(self, code: str,
                                max_fix_attempts: int = 10,
                                this_fix_attempt: int = 0):
        stdout, stderr, error_mesg = self._run_python_code(code)
        if error_mesg.strip() == "" and (stderr is None or stderr.strip() == ""):
            print("Fixed")
            return code, stdout, stderr
        elif this_fix_attempt > max_fix_attempts:
            print("ran out of fix attempts")
            return code, stdout, stderr
        else:
            print("try to fix it")
            new_code = self._fix_code(code, stdout, stderr, error_mesg)
            return self._run_and_maybe_fix_code(new_code, max_fix_attempts=max_fix_attempts,
                                                this_fix_attempt=this_fix_attempt+1)

    def _generate_code_critique(
            self, code: str,
            biomodel_id: str,
            analysis_type: str,
            stdout: str) -> str:
        plot_files: List[Path] = extract_plot_files(stdout)
        print(f"plot files: {plot_files}")
        # plot_bytes = [load_image(f) for f in plot_files]
        system_prompt = "You are an expert in Python, biochemistry, COPASI, "\
                        "and biological pathways"
        request_body = generate_stub_request_body(system_prompt)
        prompt_part1 = load_prompt("generate_code_critique_part1",
             question=self._question,
             biomodel_id=biomodel_id,
             analysis=analysis_types[analysis_type],
             code=code)
        add_user_mesg(request_body, prompt_part1)
        add_plot_files(request_body, plot_files)
        self._persist_artifact("gen_code_critique-req-body",
                               yaml_dump(request_body),
                               suffix=".yaml")
        text_output = invoke_model(model_id, request_body)
        self._persist_artifact("gen_code_critique-resp", text_output)
        return text_output

    def _evaluate_code_critique(self, code: str, critique: str) -> bool:
        """
        Given a critique from a previous inference, return True if
        the critique is suggesting changes.
        """
        agent = Agent(
            system_prompt="You are an expert in Python, biochemistry, COPASI,"\
                          " and biological pathways",
            callback_handler=None,
            model=model_id
        )
        prompt = load_prompt("evaluate_code_critique", critique=critique)
        self._persist_artifact("eval_code_critique-prompt", prompt)
        response = agent(prompt, model=model_id)
        response = str(response)
        self._persist_artifact("eval_code_critique-resp", response)
        result = extract_result_block(response)
        rv = "true" in result.lower()
        print(f"Code critique means more work is {'' if rv else 'NOT '}required")
        return rv

    def _implement_code_critique(self, code: str, critique: str) -> str:
        """
        Given a critique from a previous inference, use kiro-cli to
        update the code based on the critique.
        """
        task_md = f"""# Task: Implement Code Critique

## General Instructions
- Only use the `copasi-basico` PyPI package (imported as `from basico import *`)
- Use `matplotlib` for plotting
- Use `uuid4` for generating unique filenames
- Save all plots to: `{self._run_dir}/plots/<guid>.png`
- For each plot saved, print a line: `Plot generated: <full_path>`
- Write clean, simple Python code with no duplicated logic
- The existing code is in `simulation.py` — update it to address the critique below

## Critique to Address
{critique}

## Output
Update `simulation.py` to address all issues in the critique above.
"""
        sandbox_dir = self._create_sandbox(task_md, code=code)
        self._persist_artifact("impl_code_critique-task", task_md, suffix=".md")
        new_code = self._run_kiro_sandbox(sandbox_dir)
        self._persist_artifact("impl_code_critique-result", new_code)
        return new_code

    def _generate_final_code(self, code: str, biomodel_id: str,
                             analysis_type: str) -> Tuple[str, str, str, str]:
        code, stdout, stderr = self._run_and_maybe_fix_code(code)
        while critique := self._generate_code_critique(code, biomodel_id,
                                                       analysis_type, stdout):
            if not self._evaluate_code_critique(code, critique):
                return code, stdout, stderr, critique
            new_code = self._implement_code_critique(code, critique)
            new_new_code, stdout, stderr = self._run_and_maybe_fix_code(new_code)
            code = new_new_code

    def _generate_summary_critique(
            self, code: str,
            stdout: str,
            analysis_type: str,
            report_md: str) -> str:
        """
        We ask an LMM to generate a critique of the markdown report that was
        just generated.
        The main complication here is dealing with inline image links that point
        to plots in s3. We extract those and put them in as separate messages.
        """
        system_prompt = "You are an expert in Python, biochemistry, COPASI, "\
                        "and biological pathways"

        agent = Agent(
            system_prompt=system_prompt,
            callback_handler=PrintingCallbackHandler(),
            tools=[],
            model=model_id
        )

        def tool_hook(event: BeforeToolCallEvent):
            print("--- TOOL CALL INITIATED ---")
            # print(f"event: {event}")
            print(f"event.selected_tool: {event.selected_tool}")
            # print(f"event.invocation_state: {event.invocation_state}")
            print(f"Name: {event.tool_use['name']}")
            print(f"Input: {event.tool_use['input']}")
            print("---------------------------")

        agent.add_hook(tool_hook)

        def tool_hook(event: AfterToolCallEvent):
            print("--- TOOL CALL FINISHED ---")
            print(f"Name: {event.tool_use['name']}")
            print(f"Input: {event.tool_use['input']}")
            print(f"Result: {event.result}")
            print("---------------------------")

        agent.add_hook(tool_hook)
        prompt1 = load_prompt("generate_summary_critique_opening",
             question=self._question.strip(),
             analysis=analysis_types[analysis_type].strip(),
             code=code.strip(), stdout=stdout.strip(),
             report_md=report_md.strip())

        message = [{"text": prompt1}]
        plot_files: List[Path] = extract_plot_files(stdout)
        print(f"plot files: {plot_files}")
        if plot_files:
            if len(plot_files) == 1:
                prompt = "\nThe simulation also generated 1 plot:\n"
            else:
                prompt = f"\nThe simulation also generated {len(plot_files):,} plots:"
            message += [{"text": prompt},
                        *plot_files_2_content_blocks(plot_files)]
        md_images = extract_markdown_images(report_md)
        md_images_enc = [(alt_text, encode_image_from_URL(URL))
                         for alt_text, URL in md_images]
        # filter out inline images that point to non-existent URLs
        md_images_enc = [x for x in md_images_enc if x[1]]
        if md_images_enc:
            if len(md_images_enc) == 1:
                prompt = "\nThe simulation also generated 1 inline image:\n"
            else:
                prompt = f"\nThe simulation also generated {len(md_images_enc):,} inline images:"
            blocks = [
                (f"Inline image #{i,:} has alt_text of '{alt_text}':", image_block)
                for (i, ((alt_text, _), image_block)) in \
                     enumerate(zip(md_images_enc,
                                   plot_files_2_content_blocks(plot_files)))
            ]
            message += [{"text": prompt}, *blocks]

        message += [{"text": "\n" + load_prompt("generate_summary_critique_closing")}]
        self._persist_artifact("gen_sum_critique-message",
                               yaml_dump(message),
                               suffix=".yaml")
        # Strands SDK expects str or list[ContentBlock] — join all text parts
        # into a single string prompt (images are referenced by URL in the
        # markdown report, and the agent can use linkinator to verify them)
        prompt_str = "\n".join(
            m["text"] for m in message
            if isinstance(m, dict) and "text" in m
        )
        text_output = str(agent(prompt_str))
        self._persist_artifact("gen_sum_critique-resp", text_output)
        return text_output

    def _evaluate_summary_critique(self, report_md: str, critique: str) -> bool:
        """
        Given a critique from a previous inference, return True if
        the critique is suggesting changes.
        """
        agent = Agent(
            system_prompt="You are an expert in Python, biochemistry, COPASI,"\
                          " and biological pathways",
            callback_handler=None,
            model=model_id
        )
        prompt = load_prompt("evaluate_summary_critique", critique=critique)
        self._persist_artifact("eval_sum_critique-prompt", prompt)
        response = agent(prompt, model=model_id)
        response = str(response)
        self._persist_artifact("eval_sum_critique-resp", response)
        result = extract_result_block(response)
        rv = "true" in result.lower()
        print(f"Summary critique means more work is {'' if rv else 'NOT '}required")
        return rv

    def _implement_summary_critique(self, report_md: str, critique: str) -> str:
        """
        Given a critique from a previous inference, return True if
        the critique is suggesting changes.
        """
        agent = Agent(
            system_prompt="You are an expert in Python, biochemistry, COPASI,"\
                          " and biological pathways",
            callback_handler=None,
            model=model_id
        )
        prompt = load_prompt("implement_summary_critique", report_md=report_md,
                             critique=critique)
        self._persist_artifact("impl_sum_critique-prompt", prompt)
        response = str(agent(prompt, model=model_id))
        self._persist_artifact("impl_sum_critique-resp", response)
        new_report_md = extract_result_block(response)
        new_report_md = self._post_fix_result_md(new_report_md)
        self._persist_artifact("impl_sum_critique-result", new_report_md)
        return new_report_md

    def _generate_final_summary(
            self, biomodel_id: str, analysis_type: str,
            code: str, stdout: str, stderr: str,
            plot_files: List[Path],
            max_critique_iterations: int = 5
            ) -> Tuple[Tuple[Path, str], Tuple[Path, str]]:
        report_md = self._summarize_result(
            biomodel_id, analysis_type,
            code, stdout, stderr, plot_files)
        md_path = self._persist_artifact("report", str(report_md), suffix=".md")
        report_html = markdown_2_html(report_md)
        html_path = self._persist_artifact("report", str(report_html.data),
                                           suffix=".html")
        self._most_recent_reports = (md_path, html_path)
        iteration = 0
        while iteration < max_critique_iterations:
            critique = self._generate_summary_critique(
                code, stdout, analysis_type, report_md)
            if not critique:
                break
            if not self._evaluate_summary_critique(report_md, critique):
                print("Finished — critique found no issues")
                break
            report_md = self._implement_summary_critique(report_md, critique)
            md_path = self._persist_artifact("report", str(report_md), suffix=".md")
            report_html = markdown_2_html(report_md)
            html_path = self._persist_artifact("report", str(report_html.data),
                                               suffix=".html")
            iteration += 1
        if iteration >= max_critique_iterations:
            print(f"Reached max summary critique iterations ({max_critique_iterations})")
        return (md_path, report_md), (html_path, report_html)

    def _summarize_result(self, biomodel_id: str, analysis_type: str,
                          code: str, stdout: str, stderr: str,
                          plot_files: List[Path]) -> str:
        system_prompt = "You are an expert in Python, biochemistry, COPASI, "\
                        "and biological pathways"
        request_body = generate_stub_request_body(system_prompt)
        initial_prompt = load_prompt("summarize_result_part1",
                 question=self._question,
                 model_desc=f"{biomodel_id}: {curated_models[biomodel_id]}",
                 analysis_desc=f"{analysis_type}: {analysis_types[analysis_type]}",
                 stdout=stdout)
        self._persist_artifact("sum-result-initial-prompt", initial_prompt)
        add_user_mesg(request_body, initial_prompt)
        add_plot_files(request_body, plot_files)
        add_user_mesg(request_body, load_prompt("summarize_result_part2"))
        self._persist_artifact("sum-result-request-body", yaml_dump(request_body),
                               suffix=".yaml")
        text_output = invoke_model(model_id, request_body)
        self._persist_artifact("sum-result-resp", text_output)
        report_md = extract_result_block(text_output)
        # print_multiline("result_md> ", result_md)
        report_md += "\n## Appendices\n"
        report_md += load_prompt("summarize_result_source_code", code=code)
        report_md += load_prompt("summarize_result_stdout", stdout=stdout)
        if stderr is not None and stderr.strip() != "":
            report_md += load_prompt("summarize_result_stderr", stderr=stderr)
        cloudfront_keys = []
        plot_bytes = [load_image(path) for path in plot_files]
        for p_bytes, file_name in zip(plot_bytes, plot_files):
            cloudfront_key = str(file_name).split("/")[-1]
            try:
                save_image_to_s3(p_bytes, BUCKET, "plots/" + cloudfront_key)
            except Exception as ex:
                print(f"S3 upload skipped (serving locally): {ex}")
            cloudfront_keys.append(cloudfront_key)
        for i, cloudfront_key in enumerate(cloudfront_keys):
            report_md += load_prompt("summarize_result_one_plot", i=i,
                                     src=f"{self._plots_base_url}{cloudfront_key}")
        report_md = self._post_fix_result_md(report_md)
        return report_md

    def _replace_backticks(self, report_md: str) -> str:
        """
        We do this just before sending the report_md to 
        the LLM to make sure it doesn't get confused by
        nested triple-backticks
        """
        for tag in ["python", "markdown"]:
            report_md = report_md.replace(f"```{tag}", f"<<<<<{python}")
        report_md = report_md.replace("```", ">>>>>")

    def _post_fix_result_md(self, report_md: str) -> str:
        """
        Go thru the report markdown and fix any issues.
        """
        if "charset: UTF-8" not in report_md:
            report_md = f"charset: UTF-8\n\n{report_md}"
        report_md = make_images_self_contained(report_md, self._run_id)
        return report_md

    def generate(self):
        biomodel_id = self._choose_model(self._question)
        print(f"Chose model: {biomodel_id}")
        if biomodel_id is None or biomodel_id.lower().strip() == "none":
            return "I don't have an applicable model; sorry", None
        analysis_type = self._choose_analysis_type()
        print(f"Analysis type: {analysis_type}")
        if analysis_type is None or analysis_type.lower().strip() == "none":
            return "I don't have an applicable analysis type; sorry", None
        initial_code = self._write_copasi_code(biomodel_id, analysis_type)
        self._persist_artifact("initial-code", initial_code)
        final_code, stdout, stderr, critique = \
            self._generate_final_code(initial_code, biomodel_id, analysis_type)
        self._persist_artifact("final-code", yaml_dump({
            "code": final_code,
            "stdout": stdout,
            "stderr": stderr,
            "critique": critique
        }), suffix=".yaml")
        plot_files: List[Path] = extract_plot_files(stdout)
        print(f"plot files: {plot_files}")
        return self._generate_final_summary(
            biomodel_id, analysis_type,
            final_code, stdout, stderr, plot_files)

