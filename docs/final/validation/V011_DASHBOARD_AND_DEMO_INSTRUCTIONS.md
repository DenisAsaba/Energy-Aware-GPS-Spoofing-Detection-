# README: saved-results dashboard, detector demo and curated M10 evidence

Run commands from the repository root. This guide covers the bounded technical release: existing research code, one saved-case detector demonstration, a read-only saved-results viewer, and selected frozen evidence. It does not claim that every historical experiment can be reproduced from a clean clone.

## Purpose and implemented scope

This simulation-only EV study separates GPS observations, causal GPS-derived features, M5/M8 predictions, offline labels, routing actions and recorded battery energy. M9 is historical detector-output fusion, not independent physical sensor fusion. The saved viewer does not monitor vehicles or run detectors. No new SUMO experiment, fitting or tuning is needed for the commands below.

The preferred academic presentation remains V011 (the original V009 visual design with nine content improvements). Final presentation/report/paper publication is held for separate approval and privacy review; older tracked reports remain historical documents and are not substituted for those final files.

## Environment and installation requirements

Use an existing compatible Python scientific environment. The locally verified reference versions are Python 3.14.6, NumPy 2.5.4, Matplotlib 3.11.2, PyYAML 6.0.3, TraCI/sumolib 1.28.0, Streamlit 1.66.1, Plotly 6.9.0 and pandas 3.0.6. SUMO 1.28.0 is the historical simulator. SUMO installation is required only for simulation workflows, not the saved-case demo or HTML viewer.

For a separately provisioned environment, the Python dependencies used by the research modules are NumPy, Matplotlib, PyYAML, TraCI and sumolib. The optional Streamlit telemetry viewer additionally uses the packages in `requirements-dashboard.txt`. No package was installed by this release procedure. A complete locked environment is not supplied; cross-version equivalence is not established.

Verify dependencies without installing anything:

```powershell
python --version
python -c "import numpy, matplotlib, yaml, traci, sumolib; print(numpy.__version__, matplotlib.__version__, yaml.__version__, traci.__version__, sumolib.__version__)"
```

To preserve the published raw bytes of frozen CSV/JSON artifacts, configure line-ending conversion off in a fresh research checkout:

```powershell
git -c core.autocrlf=false clone --config core.autocrlf=false https://github.com/DenisAsaba/Energy-Aware-GPS-Spoofing-Detection-.git
Set-Location -LiteralPath 'Energy-Aware-GPS-Spoofing-Detection-'
```

Other checkout line-ending policies can change raw-byte hashes without changing numeric CSV values. Do not rewrite historical files or bypass preservation guards to compensate. No repository-wide `.gitattributes` or global Git configuration was added by this bounded release.

## Implementation and data organization

| Path | Role |
|---|---|
| `src/detection/gps_only.py` | Existing M5 GPS-only feature/rule implementation |
| `src/detection/m8_detector.py` | Existing M8 GPS-derived features and persistence |
| `src/detection/m9_hybrid.py` | Historical correlated-output fusion |
| `src/experiments/m10_phase4_adapters.py` | Four-column input contract and frozen detector adapters |
| `demo/symposium_demo_v008.py` | Unchanged saved-case detector entry point; historical filename retained |
| `demo/demo_assets/` | Saved operational GPS, separate offline labels/truth, frozen predictions/settings and route/battery example |
| `dashboard/saved_results/index.html` | Self-contained local results viewer |
| `evidence/m10/` | Accepted global/per-condition rates, configuration provenance and curated Phase 4/5/8 evidence |
| `docs/final/validation/RQ_EVIDENCE_MAP.md` | Formal/presentation research-question mapping |

The eight research modules bundled in the Desktop demonstration already exist under canonical `src/`; no second implementation tree is published. The demo locates that tree relative to this repository. `ASSET_SOURCE_MANIFEST.csv` preserves original source identifiers as repository-relative provenance paths; its captured hashes and byte counts are unchanged. Those identifiers refer to the original study layout, not a promise that every full historical source directory is distributed in this curated subset.

Operational detector columns are exactly `time_s, vehicle_id, gps_x_m, gps_y_m`. Time is seconds and X/Y are local SUMO meters, not geographic degrees. Labels, simulator truth and position-error analysis remain offline. The saved representative case uses 1 s sampling, independent zero-mean Gaussian GPS noise with 3 m standard deviation per coordinate axis, simulation seed 10001 and recorded per-case seeds/settings. See `evidence/m10/EXPERIMENT_PROVENANCE.json` and `demo/demo_assets/provenance.json`.

## Launch the dashboard

Open `dashboard/saved_results/index.html` in a browser, or from PowerShell:

```powershell
Start-Process (Join-Path (Get-Location) 'dashboard/saved_results/index.html')
```

No server, network, API key or Python dashboard dependency is needed for this HTML viewer. Choose a GPS condition, M5/M8 display, or Overview / GPS observations / Routes and battery. Presentation view changes display density only. Its charts and values are embedded saved results, not fresh detector output. Internal V010 provenance labels intentionally remain unchanged.

The older Streamlit app is already tracked at `src/dashboard/app.py`. It additionally requires local telemetry and the fixed ignored `reports/m10/phase6/m10_gui_direct_07/summary.json`; those are not supplied by this curated publication. New timestamped GUI runs do not automatically replace that selected historical summary. This is why the new self-contained viewer is the portable saved-results entry point.

## Execute the actual frozen detector demonstration

Use an output directory outside the repository; it must not already exist:

```powershell
python -B -X utf8 demo/symposium_demo_v008.py --condition jump --include-fusion --output-dir ../EV_GPS_DEMO_REVIEW_001
```

Choose a new output name for every run. The existing script refuses overwrites. It does not run SUMO, fit thresholds or tune a detector. It processes 229 saved GPS observations (228 eligible), executes canonical M5/M8 code, and verifies each full prediction signature against its frozen stream. Expected alarm samples: M5 21, M8 34; expected single-case TP/TN/FP/FN: M5 2/204/19/3, M8 4/193/30/1. Historical M9 fusion executes separately. Global accepted metrics printed afterward are loaded saved research evidence, not estimated from this one case.

If the execution fails, report the failure; do not describe saved screenshots or prior logs as successful fresh execution. The script's default `demo/outputs/` is local generated output; do not stage it. No new ignore rule is required for the explicit outside-repository output command above.

Existing no-simulation tests that can be run independently:

```powershell
python -B -m unittest tests.test_dashboard tests.test_m9_hybrid -v
```

Do not run the full simulation test suite or historical campaign entry points as part of this saved-evidence demonstration. Frozen thresholds/models are read only; fitting/calibration and full campaign reproduction are outside this release procedure.

## Dataset and experimental evidence

The accepted matrix contains 10 legal routes × 3 traffic profiles = 30 physical trips; five observation conditions produce 150 dependent GPS cases, evaluated by two detectors in 300 cases. Each detector has 53,735 inputs, 150 excluded first fixes and 53,585 eligible samples. Mirrored or derived files are not additional independent trips.

| Metric (%) | M5 | M8 |
|---|---:|---:|
| Accuracy | 86.60 | 85.03 |
| Precision | 28.37 | 31.85 |
| Attack-sample recall | 19.30 | 39.08 |
| F1 | 22.97 | 35.10 |
| Normal-only FPR | 5.45 | 8.80 |
| Pooled inactive FPR | 5.63 | 9.66 |
| Event coverage | 100.0 | 97.5 |

The majority baseline has 89.64% accuracy and zero attack recall. Event coverage requires any eligible alarm during the active interval; onset carry-in may count. It is not sample recall or confirmed attack recognition. The evidence directory includes the complete 300-row case-count table, condition/event tables, historical frozen detector provenance, held-out policy comparisons, and selected response controls. It does not contain every full-matrix GPS/prediction/battery stream.

## Limitations and provenance

M8 detects more attack samples; M5 has fewer false alarms. Six held-out normal policy pairs are neutral. Four selected response pairs show roughly 55–66 Wh less recorded net energy under fixed observation replay, while generic scheduled holds reproduce both eligible enabled controls. General energy savings and universal attack-specific attribution were not established. Recorded net Wh equals consumed minus regenerated energy; a 1 s terminal battery gap remains.

The results are bounded to synthetic dependent cases, configured noise/traffic and the evaluated routes/seeds/intensities. Independent physical sensor fusion, real-vehicle validation, broader untouched route/intensity transfer and complete closed-loop/terminal accounting remain future work. Existing `docs/REPRODUCIBILITY_LIMITATIONS.md` documents unresolved historical M8/M9 raw-byte provenance and missing historical inputs. This publication does not repair, hide or bypass those guards. Full historical reproducibility is not claimed.
