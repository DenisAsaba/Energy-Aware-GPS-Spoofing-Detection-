
from src.experiments.m10_phase6_visual import ROOT, freeze, load_map, simulate
from src.experiments.m10_phase3 import seed_for

cfg, settings, model, detectors, attacks, frozen = freeze(
    ROOT / "config/m10_phase6.yaml"
)

case = {
    "stage": "smoke",
    "seed": 62001,
    "profile": "no_traffic",
    "condition": "offset",
    "family": "protected_M8"
}

traffic = ROOT / "reports/m10/phase6/m10_gui_demo_01/traffic/62001_no_traffic/traffic.rou.xml"
from datetime import datetime
out = ROOT / f"reports/m10/phase6/m10_gui_{datetime.now():%Y%m%d_%H%M%S_%f}"

assert traffic.is_file(), "Traffic file missing"
assert not out.exists(), "Output folder already exists"

traffic_seed = seed_for(cfg["traffic_seed_base"], "smoke", "62001", "no_traffic")
gps_seed = seed_for(cfg["gps_seed_base"], "smoke", "62001", "no_traffic")
attack_seed = seed_for(cfg["attack_seed_base"], "smoke", "62001", "no_traffic", "offset")

print("Starting M10 EV visualization...", flush=True)

result = simulate(
    out, case, cfg, settings, model, detectors, attacks,
    load_map(), traffic, traffic_seed, gps_seed, attack_seed
)

print("SIMULATION COMPLETED SUCCESSFULLY")
print("Arrival:", result["arrival_s"])
print("Net energy (Wh):", result["net_wh"])
print("M8 alerts:", result["detectors"]["M8"]["alert_samples"])
print("Protection activations:", result["protection_activations"])
