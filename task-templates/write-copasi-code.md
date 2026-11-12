# Task: Write, Run and Refine a COPASI Simulation

You own the whole job of producing a working simulation that answers the
question below. Write the code, run it, fix it, critique it and improve it
until it answers the question well. When you finish, `simulation.py` in this
directory must be the final version.

## Question to Answer
{question}

## BioModels Model to Use
{biomodels_id}

## Analysis Type
{analysis_type}: {analysis_type_desc}

## Coding Rules
- Only use the `copasi-basico` PyPI package (imported as `from basico import *`)
- Use `matplotlib` for plotting (call `matplotlib.use("Agg")` before importing `pyplot`)
- Use `uuid4` for generating unique filenames
- Save every plot to the directory named by the `PLOTS_DIR` environment
  variable: `os.path.join(os.environ["PLOTS_DIR"], f"{{uuid4()}}.png")`
- For each plot saved, print a line: `Plot generated: <full_path>`
- Print the key numeric results to stdout so the output alone is informative
- Write clean, simple Python code with no duplicated logic

## Workflow
1. Write `simulation.py`.
2. Run it with exactly this command (this interpreter has `copasi-basico`
   installed):

   ```
   PLOTS_DIR={scratch_plots_dir} {python} simulation.py
   ```

3. If it exits non-zero or prints errors or tracebacks on stderr, fix the code
   and run it again. Make at most {max_fix_attempts} fix attempts.
4. Once it runs cleanly, critique the result. Read the stdout and open every
   plot it generated, then check:
   - Does it answer the question above with the analysis type above?
   - Does it use model {biomodels_id}?
   - If it clamps or knocks out a species, is it the right species?
   - Do the plots show what the question asks about, with labelled axes,
     titles and legends?
   - Is the code simple, with no duplicated logic?
5. If the critique finds problems, update `simulation.py`, run it again and
   repeat from step 3. Do at most {max_critique_iterations} critique rounds.
6. Write `NOTES.md` with your final critique: what the simulation does, what
   you checked, and any limitations that remain.

## Example Code for This Analysis Type
```python
{example_code}
```

## Output
- `simulation.py`: the final, working simulation
- `NOTES.md`: your final critique

Only create or modify `simulation.py` and `NOTES.md` (plus plots under
`{scratch_plots_dir}`). Do not change anything outside this directory.
