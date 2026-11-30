# Experiments

The [known-parent margin attribution report](MARGIN_ATTRIBUTION.md) contains the
first-rejection results, paired comparisons, verification receipt, and replay commands.

`reproduce_v12_g2_extended.py` reruns the frozen extended G2 experiment set.

This can be CPU-intensive. For ordinary setup verification use:

```bash
python workcell.py verify-baseline
```

Create new experiment workspaces with:

```bash
python workcell.py new-experiment --name margin-attribution
```

Generated experiment runs belong under `experiment_runs/`, which is ignored by Git until a reviewed result is intentionally promoted.
