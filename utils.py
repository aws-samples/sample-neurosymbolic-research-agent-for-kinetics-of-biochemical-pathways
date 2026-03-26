import re, yaml, base64, sys, subprocess, os, yaml, time
from typing import List, Tuple
from pathlib import Path


class ForcedLiteralDumper(yaml.Dumper):
    """
    Custom YAML dumper that forces multi-line strings to use literal style.
    """
    
    def write_line_break(self, data=None):
        super().write_line_break(data)

    def choose_scalar_style(self):
        if self.event.value and "\n" in self.event.value:
            # Force literal style for multi-line strings
            return "|"
        return super().choose_scalar_style()


def repr_str(dumper, data):
    """
    Custom representation for strings in YAML.
    """
    assert isinstance(data, str)
    if "\n" in data:
        return dumper.represent_scalar('tag:yaml.org,2002:str',
                                       data, style='|')
    else:
        return dumper.represent_scalar('tag:yaml.org,2002:str', data)


def repr_list(dumper, data):
    """
    Custom representation for lists in YAML.
    """
    assert isinstance(data, list)
    if all(isinstance(x, (int, float)) for x in data):
        return dumper.represent_sequence("tag:yaml.org,2002:seq",
                                         data, flow_style=True)
    else:
        return dumper.represent_sequence("tag:yaml.org,2002:seq",
                                         data, flow_style=False)


ForcedLiteralDumper.add_representer(str, repr_str)
ForcedLiteralDumper.add_representer(list, repr_list)


def yaml_dump(obj) -> str:
    """
    Custom version of yaml.dump that uses ForcedLiteralDumper.
    """
    return yaml.dump(obj, Dumper=ForcedLiteralDumper,
                     default_flow_style=False, width=float('inf')).strip()


def run_python_code(code_string: str):
    """
    Runs a string of Python code in a new process and captures stdout/stderr.
    """
    try:
        start_time = time.time()
        duration = 0
        # Command to execute the Python interpreter with the code string as an argument
        # We use sys.executable to ensure the same interpreter is used
        command = [sys.executable, "-c", code_string]
        result = subprocess.run(
            command,
            capture_output=True, # Captures stdout and stderr to result.stdout/stderr
            text=True,           # Decodes output as strings (instead of bytes)
            check=True           # Raises an exception if the command fails
        )
        return result.stdout, result.stderr, "", time.time() - start_time
    except subprocess.CalledProcessError as e:
        return (e.stdout, e.stderr,
                f"Process failed with exit code {e.returncode}", time.time() - start_time)
    except Exception as e:
        return "", "", str(e), time.time() - start_time


def remove_image(obj):
    if isinstance(obj, dict):
        return {
            k: "elided" if k == "data" else remove_image(v)
            for k, v in obj.items()
        }
    elif isinstance(obj, list):
        return [remove_image(x) for x in obj]
    else:
        return obj


def encode_image(path: Path) -> Tuple[bytes, str]:
    """
    Return the base64-encoded contents plus the media type.
    """
    with open(path, "rb") as image_file:
        image_base64 = base64.b64encode(image_file.read()).decode('utf-8')
    media_type_map = {
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.png': 'image/png',
        '.gif': 'image/gif',
        '.webp': 'image/webp'
    }
    file_ext = os.path.splitext(path)[1].lower()
    media_type = media_type_map.get(file_ext, 'image/jpeg')
    return image_base64, media_type


def load_prompt(prompt_id: str, **kwargs):
    templates = load_yaml(Path.cwd() / "prompts.yaml")
    template = templates[prompt_id]
    return template.format(**kwargs) if kwargs else template


def load_example_code(analysis_type: str, **kwargs):
    templates = load_yaml(Path.cwd() / "example-code.yaml")
    template = templates[analysis_type]
    return template.format(**kwargs) if kwargs else template


def load_yaml(path: Path):
    return yaml.safe_load(path.read_text())


def print_multiline(prefix: str, contents: str):
    """
    Print contents line by line, prefixing each line with prefix.
    """
    try:
        if contents is None:
            print(f"{prefix}None")
        else:
            for line in contents.split("\n"):
                print(f"{prefix}{line}")
    except Exception as ex:  # pylint: disable=broad-except
        print(ex)


def strip(s):
    """
    Safe version of s.strip()
    
    >>> strip(None) == None
    s: Caught 'NoneType' object has no attribute 'strip'
    True

    >>> strip(42)
    s: Caught 'int' object has no attribute 'strip'
    42

    >>> strip(" hello ")
    'hello'

    >>> strip("\thello")
    'hello'
    """
    try:
        return s.strip()
    except Exception as ex:  # pylint: disable=broad-except
        print(f"s: Caught {ex}")
        return s


def extract_code_blocks(text: str) -> List[dict]:
    """
    Given the response from an LLM inference, extract
    and return the strings enclosed by ```...```
    """
    pattern = r'```([a-zA-Z0-9_-]*)\n(.*?)```'
    matches = re.findall(pattern, text, re.DOTALL)
    rv = [dict(type=strip(pair[0]), contents=strip(pair[1]))
          for pair in matches]
    return rv


def extract_result_block(text: str) -> str:
    code_blocks = extract_code_blocks(text)
    result_blocks = [block for block in code_blocks if block["type"] == "result"]
    if len(result_blocks) == 1:
        return result_blocks[0]["contents"]
    else:
        print("Warning, failed to find a single 'result' block")
        return None