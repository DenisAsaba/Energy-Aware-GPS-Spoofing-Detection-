"""Seeded background traffic on unchanged M10 routes; Phase 2 only."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import random
import shutil
import subprocess
import xml.etree.ElementTree as ET

import yaml

from src.experiments.m10_phase1 import ROOT, edge, snapshot, validate_network, write_json, write_xml


def traffic_routes() -> dict[str, list[str]]:
    """Acyclic passenger through-routes, with no stops or rerouting."""
    result={}
    for y in [1,2,3]:
        seq=[edge((x,y),(x+1,y)) for x in range(4)]
        if y==2:seq=["origin_approach",*seq,"destination_exit"]
        result[f"bg_east_row{y}"]=seq
    for x in [1,2,3]:
        result[f"bg_north_col{x}"]=[edge((x,y),(x,y+1)) for y in range(4)]
    return result


def make_schedule(rate_vph: float, window_s: float, seed: int) -> list[dict]:
    """Poisson arrivals with independent RNG; fixed per-vehicle speed factors."""
    if rate_vph<0 or window_s<=0:raise ValueError("Invalid demand settings")
    if rate_vph==0:return []
    rng=random.Random(seed);time=0.;rows=[]
    names=list(traffic_routes());weights=[.12,.4,.12,.12,.12,.12]
    while True:
        time+=rng.expovariate(rate_vph/3600.)
        if time>=window_s:break
        rows.append({"vehicle_id":f"bg_{len(rows):05d}","scheduled_depart_s":round(time,6),
                     "route_id":rng.choices(names,weights=weights,k=1)[0],
                     "speed_factor":round(rng.uniform(.85,1.15),6)})
    return rows


def csv_new(path: Path, rows: list[dict], fields: list[str] | None=None) -> None:
    with path.open("x",newline="",encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=fields or list(rows[0]));writer.writeheader();writer.writerows(rows)


def create_run_directory(root: Path, run_id: str) -> Path:
    if not run_id or any(not(c.isalnum() or c in "-_") for c in run_id):raise ValueError("Invalid run ID")
    path=root/run_id;path.mkdir(parents=True,exist_ok=False);return path


def write_traffic(directory: Path, schedule: list[dict]) -> Path:
    """Create one immutable traffic file shared by all EV route comparisons."""
    directory.mkdir(exist_ok=False)
    root=ET.Element("routes")
    ET.SubElement(root,"vType",id="m10_bg",vClass="passenger",accel="2.6",decel="4.5",tau="1.2",
                  minGap="2.5",length="5.0",maxSpeed="16.0",sigma="0.5",speedDev="0")
    for name,edges in traffic_routes().items():ET.SubElement(root,"route",id=name,edges=" ".join(edges))
    for row in schedule:
        ET.SubElement(root,"vehicle",id=row["vehicle_id"],type="m10_bg",route=row["route_id"],
                      depart=str(row["scheduled_depart_s"]),speedFactor=str(row["speed_factor"]),departSpeed="0")
    path=directory/"traffic.rou.xml";write_xml(path,root)
    csv_new(directory/"traffic_schedule.csv",schedule,["vehicle_id","scheduled_depart_s","route_id","speed_factor"])
    return path


def validate_traffic(network: Path) -> None:
    import sumolib
    net=sumolib.net.readNet(str(network))
    for route in traffic_routes().values():
        edges=[net.getEdge(e) for e in route]
        if any(not e.allows("passenger") for e in edges):raise ValueError("Background passenger route forbidden")
        for a,b in zip(edges,edges[1:]):
            if not any(c.getFromLane().allows("passenger") and c.getToLane().allows("passenger") for c in a.getConnections(b)):
                raise ValueError("Disconnected background traffic route")


def battery_metrics(path: Path, vehicle: str, initial_charge_wh: float=25000.) -> dict:
    """Account through the last emitted EV state, not empty arrival timesteps."""
    records=[(float(t.get("time")),v) for t in ET.parse(path).getroot().findall("timestep")
             for v in t.findall("vehicle") if v.get("id")==vehicle]
    if not records:raise ValueError("No EV battery output")
    signed=[float(v.get("energyConsumed")) for _,v in records]
    if not all(math.isfinite(x) for x in signed):raise ValueError("Non-finite battery output")
    consumed=sum(max(x,0.) for x in signed);regen=sum(max(-x,0.) for x in signed)
    net=consumed-regen;drop=initial_charge_wh-float(records[-1][1].get("actualBatteryCapacity"))
    if abs(net-drop)>1e-5:raise ValueError("Battery charge-drop balance failed")
    return {"consumed_wh":consumed,"regenerated_wh":regen,"net_wh":net,
            "battery_last_time_s":records[-1][0],"energy_balance_error_wh":net-drop}


def completion_valid(row: dict) -> bool:
    return bool(row["arrived"] and row["executed_sequence_matches"] and row["teleports"]==0
                and row["background_admitted"]==row["background_scheduled"]
                and row["background_arrived"]==row["background_scheduled"])


def run_trip(cfg: dict, profile: str, profile_cfg: dict, route: dict,
             schedule: list[dict], traffic: Path, directory: Path) -> dict:
    import traci
    directory.mkdir(exist_ok=False)
    xml=ET.parse(ROOT/"sumo/m10/m10.rou.xml").getroot();xml.find("vehicle").set("route",route["route_id"])
    # All EV attributes, parameter children, ten definitions and fixed signals retained.
    write_xml(directory/"ev.rou.xml",xml)
    command=[shutil.which("sumo") or "sumo","-n",str(ROOT/"sumo/m10/m10.net.xml"),
             "-r",str(directory/"ev.rou.xml")+","+str(traffic),"--seed",str(cfg["simulation_seed"]),
             "--step-length",str(cfg["step_s"]),"--end",str(cfg["end_s"]),
             "--tripinfo-output",str(directory/"tripinfo.xml"),"--tripinfo-output.write-unfinished","true",
             "--battery-output",str(directory/"battery.xml"),"--device.battery.probability","0",
             "--precision","10","--no-step-log","true","--duration-log.disable","true",
             "--time-to-teleport","-1","--log",str(directory/"sumo.log")]
    write_json(directory/"command.json",command)
    admitted=set();completed=set();admitted_at_ev_arrival=None;teleports=0;ev_arrived=False
    sequence=[];telemetry=[];counts=[];peak=0;ev_peak=0
    traci.start(command)
    try:
        while traci.simulation.getMinExpectedNumber()>0 and traci.simulation.getTime()<cfg["end_s"]:
            traci.simulationStep();time=traci.simulation.getTime()
            admitted.update(v for v in traci.simulation.getDepartedIDList() if v.startswith("bg_"))
            arrived=traci.simulation.getArrivedIDList();completed.update(v for v in arrived if v.startswith("bg_"))
            teleports+=len(traci.simulation.getStartingTeleportIDList())
            ids=traci.vehicle.getIDList();active=sum(v.startswith("bg_") for v in ids);peak=max(peak,active)
            if "m10_ev_001" in arrived:
                ev_arrived=True;admitted_at_ev_arrival=len(admitted)
            counts.append({"time_s":time,"active_background":active,"background_admitted":len(admitted),"background_arrived":len(completed)})
            if "m10_ev_001" not in ids:continue
            ev_peak=max(ev_peak,active);road=traci.vehicle.getRoadID("m10_ev_001")
            if road and not road.startswith(":") and (not sequence or sequence[-1]!=road):sequence.append(road)
            telemetry.append({"time_s":time,"road_id":road,"distance_m":traci.vehicle.getDistance("m10_ev_001"),
                              "speed_mps":traci.vehicle.getSpeed("m10_ev_001"),"background_active":active,
                              "totalEnergyConsumed":float(traci.vehicle.getParameter("m10_ev_001","device.battery.totalEnergyConsumed")),
                              "totalEnergyRegenerated":float(traci.vehicle.getParameter("m10_ev_001","device.battery.totalEnergyRegenerated"))})
    finally:traci.close()
    csv_new(directory/"telemetry.csv",telemetry)
    csv_new(directory/"traffic_counts.csv",counts)
    trips=ET.parse(directory/"tripinfo.xml").getroot().findall("tripinfo")
    ev=next((t for t in trips if t.get("id")=="m10_ev_001"),None)
    if ev is None:raise ValueError("No EV tripinfo")
    requested={r["vehicle_id"]:r["scheduled_depart_s"] for r in schedule}
    bg=[{"vehicle_id":t.get("id"),"scheduled_depart_s":requested[t.get("id")],"actual_depart_s":t.get("depart"),
         "depart_delay_s":t.get("departDelay"),"arrival_s":t.get("arrival"),"duration_s":t.get("duration")}
        for t in trips if t.get("id","").startswith("bg_")]
    csv_new(directory/"background_admission.csv",bg,["vehicle_id","scheduled_depart_s","actual_depart_s","depart_delay_s","arrival_s","duration_s"])
    energy=battery_metrics(directory/"battery.xml","m10_ev_001")
    row={"route_id":route["route_id"],"category":route["category"],"traffic_profile":profile,
         "simulation_seed":cfg["simulation_seed"],"traffic_seed":profile_cfg["traffic_seed"],"step_s":cfg["step_s"],
         "demand_vph":profile_cfg["vehicles_per_hour"],"realized_schedule_vph":len(schedule)*3600/cfg["demand_window_s"],
         "schedule_sha256":hashlib.sha256(traffic.read_bytes()).hexdigest(),
         "arrived":ev_arrived and float(ev.get("arrival"))>=0,"route_distance_m":float(ev.get("routeLength")),
         "travel_time_s":float(ev.get("duration")),"arrival_s":float(ev.get("arrival")),"ev_depart_delay_s":float(ev.get("departDelay")),
         "ev_waiting_time_s":float(ev.get("waitingTime")),"ev_time_loss_s":float(ev.get("timeLoss")),
         "teleports":teleports,"executed_sequence_matches":sequence==route["edges"],**energy,
         "background_scheduled":len(schedule),"background_admitted":len(admitted),"background_arrived":len(completed),
         "background_admitted_by_ev_arrival":admitted_at_ev_arrival,
         "background_peak_active":peak,"background_peak_during_ev":ev_peak,
         "background_mean_depart_delay_s":sum(float(x["depart_delay_s"]) for x in bg)/len(bg) if bg else 0.,
         "background_max_depart_delay_s":max((float(x["depart_delay_s"]) for x in bg),default=0.),
         "simulation_final_time_s":counts[-1]["time_s"]}
    row["battery_terminal_gap_s"]=row["arrival_s"]-energy["battery_last_time_s"]
    row["energy_scope"]="Last emitted EV battery state; arrival-step state may be unavailable"
    if row["arrived"] and not 0<=row["battery_terminal_gap_s"]<=cfg["step_s"]:
        raise ValueError("Battery terminal gap exceeds one simulation timestep")
    write_json(directory/"summary.json",row)
    return row


def comparisons(rows: list[dict]) -> list[dict]:
    normal={r["route_id"]:r for r in rows if r["traffic_profile"]=="no_traffic"}
    return [{"route_id":r["route_id"],"traffic_profile":r["traffic_profile"],"arrived":r["arrived"],
             "travel_time_s":r["travel_time_s"],"net_wh":r["net_wh"],
             "travel_time_delta_vs_no_traffic_s":r["travel_time_s"]-normal[r["route_id"]]["travel_time_s"],
             "net_energy_delta_vs_no_traffic_wh":r["net_wh"]-normal[r["route_id"]]["net_wh"]} for r in rows]


def run(config: Path, run_id: str) -> Path:
    cfg=yaml.safe_load(config.read_text());parent=ROOT/"reports/m10/phase2";out=parent/run_id
    if not run_id or any(not(c.isalnum() or c in "-_") for c in run_id):raise ValueError("Invalid run ID")
    if out.exists():raise FileExistsError(out)
    routes=json.loads((ROOT/"sumo/m10/route_inventory.json").read_text())
    validate_network(ROOT/"sumo/m10/m10.net.xml",routes);validate_traffic(ROOT/"sumo/m10/m10.net.xml")
    protected=snapshot(ROOT,out)
    create_run_directory(parent,run_id);write_json(out/"protected_before.json",protected);write_json(out/"config_snapshot.json",cfg)
    write_json(out/"environment.json",{"sumo":subprocess.check_output([shutil.which("sumo"),"--version"],text=True).splitlines()[0],
                                     "coordinate_system":"SUMO local x/y meters","ev_depart_s":0,"traffic_model":"seeded Poisson arrivals, finite acyclic through-routes"})
    rows=[]
    try:
        for name,profile in cfg["profiles"].items():
            schedule=make_schedule(profile["vehicles_per_hour"],cfg["demand_window_s"],profile["traffic_seed"])
            traffic=write_traffic(out/name,schedule)
            write_json(out/name/"demand.json",{"scheduled":len(schedule),"expected_vph":profile["vehicles_per_hour"],
                                              "realized_schedule_vph":len(schedule)*3600/cfg["demand_window_s"],"window_s":cfg["demand_window_s"],"seed":profile["traffic_seed"]})
            for route in routes:
                row=run_trip(cfg,name,profile,route,schedule,traffic,out/name/route["route_id"]);rows.append(row)
                print(f"{name}/{route['route_id']}: arrived={row['arrived']}, time={row['travel_time_s']} s, net={row['net_wh']:.6f} Wh, admitted={row['background_admitted']}/{len(schedule)}",flush=True)
        csv_new(out/"route_metrics.csv",rows);csv_new(out/"comparison_summary.csv",comparisons(rows))
        write_json(out/"validation.json",{"planned_ev_trips":30,"recorded_trips":len(rows),"successful_trips":sum(completion_valid(r) for r in rows),
                                         "battery_terminal_gap_at_most_one_step_all":all(0<=r["battery_terminal_gap_s"]<=r["step_s"] for r in rows)})
        if len(rows)!=30 or not all(completion_valid(r) for r in rows):raise RuntimeError("Phase 2 trip acceptance failed; inspect retained outputs")
    finally:
        after=snapshot(ROOT,out);changed=[p for p,h in protected.items() if after.get(p)!=h]
        write_json(out/"preservation_check.json",{"protected_count":len(protected),"changed_or_missing":changed})
        if changed:raise RuntimeError(f"Protected files changed: {changed}")
    return out


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--config",type=Path,default=ROOT/"config/m10_phase2.yaml");parser.add_argument("--run-id",required=True)
    args=parser.parse_args();print(run(args.config,args.run_id))


if __name__=="__main__":main()
