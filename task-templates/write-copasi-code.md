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
- For a time course, run it until the species you report have settled (see
  "Running Until It Settles" below)
- Write clean, simple Python code with no duplicated logic

## Running Until It Settles
This applies to time courses. It does not apply to steady-state or sensitivity
calculations, which do not run over time.

- Choose a duration that suits the model's timescale. Do not copy the duration
  from the example code: the example shows how to use the API, and its duration
  and parameters are illustrative, not recommendations.
- A species has settled when, over the last 10% of the time course, it changes
  by less than 0.1% of its largest value in the run (or by less than 1e-6 if
  its largest value is 0). A clamped species has settled.
- For every time course you run, wild type and perturbed alike, print one line
  per species you report, in exactly this form:

  ```
  Settling check: <species> settled=<yes|no> change_over_last_10pct=<number>
  ```

- If any reported species has not settled, double the duration and run again.
  Repeat this up to 5 times.
- If species still have not settled (a very slow process, or an oscillation),
  keep the longest run and leave the `settled=no` lines as they are. Say so in
  `NOTES.md`. For an oscillating system, make sure the run covers several full
  periods.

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
   - For a time course: do the `Settling check` lines show every reported
     species as settled? If not, did you extend the run, as far as the rules
     above allow?
   - Is the code simple, with no duplicated logic?
5. If the critique finds problems, update `simulation.py`, run it again and
   repeat from step 3. Do at most {max_critique_iterations} critique rounds.
6. Write `NOTES.md` with your final critique: what the simulation does, what
   you checked, whether every reported species had settled, and any
   limitations that remain.

## Example Code for This Analysis Type
```python
{example_code}
```

## Output
- `simulation.py`: the final, working simulation
- `NOTES.md`: your final critique

Only create or modify `simulation.py` and `NOTES.md` (plus plots under
`{scratch_plots_dir}`). Do not change anything outside this directory.
