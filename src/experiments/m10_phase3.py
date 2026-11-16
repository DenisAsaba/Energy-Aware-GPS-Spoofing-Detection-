"""Offline M10 GPS observations and attack labels from unchanged Phase 2 truth."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import yaml

from src.experiments.m10_phase1 import ROOT, snapshot, write_json
from src.experiments.m10_phase2 import create_run_directory, csv_new

GPS_FIELDS=["time_s","vehicle_id","gps_x_m","gps_y_m"]


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="",encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seed_for(base: int, *identity: str) -> int:
    """Stable seed derivation independent of case ordering and Python hash salt."""
    return int.from_bytes(hashlib.sha256((str(base)+"|"+"|".join(identity)).encode()).digest()[:4],"big")


def vector(magnitude: float, direction_deg: float) -> tuple[float,float]:
    """M3 compass convention: zero north, 90 east, clockwise in local meters."""
    radians=math.radians(direction_deg)
    return magnitude*math.sin(radians),magnitude*math.cos(radians)


def load_truth(directory: Path, step_s: float) -> list[dict]:
    """Validate source clocks and keyed energy/speed/road alignment before reuse."""
    telemetry=read_csv(directory/"telemetry.csv")
    import xml.etree.ElementTree as ET
    samples=[(float(t.get("time")),v) for t in ET.parse(directory/"battery.xml").getroot().findall("timestep")
             for v in t.findall("vehicle") if v.get("id")=="m10_ev_001"]
    if len(samples)!=len(telemetry) or not samples:raise ValueError("Source truth sample-count mismatch")
    result=[]
    for (time,v),row in zip(samples,telemetry):
        if abs(float(row["time_s"])-(time+step_s))>1e-9:raise ValueError("Source clock alignment mismatch")
        if v.get("lane").rsplit("_",1)[0]!=row["road_id"]:raise ValueError("Source lane/road mismatch")
        for key,attribute in [("speed_mps","speed"),("totalEnergyConsumed","totalEnergyConsumed"),("totalEnergyRegenerated","totalEnergyRegenerated")]:
            if abs(float(row[key])-float(v.get(attribute)))>1e-7:raise ValueError("Source telemetry/battery mismatch")
        item={"time_s":time,"telemetry_time_s":float(row["time_s"]),"vehicle_id":v.get("id"),
              "x_m":float(v.get("x")),"y_m":float(v.get("y")),"speed_mps":float(v.get("speed")),
              "acceleration_mps2":float(v.get("acceleration")),"road_id":row["road_id"],"lane_id":v.get("lane"),
              "distance_m":float(row["distance_m"]),"battery_charge_wh":float(v.get("actualBatteryCapacity")),
              "battery_capacity_wh":float(v.get("maximumBatteryCapacity")),
              "total_consumed_wh":float(v.get("totalEnergyConsumed")),"total_regenerated_wh":float(v.get("totalEnergyRegenerated"))}
        if not all(math.isfinite(value) for value in item.values() if isinstance(value,float)):raise ValueError("Non-finite simulator truth")
        if result and time-result[-1]["time_s"]!=step_s:raise ValueError("Nonuniform source sampling")
        result.append(item)
    return result


def normal_gps(truth: list[dict], std_m: float, seed: int) -> list[dict]:
    """Match M2 independent per-axis Gaussian draws and .15g serialization."""
    if not math.isfinite(std_m) or std_m<0:raise ValueError("Invalid GPS standard deviation")
    noise=np.random.default_rng(seed).normal(0.,std_m,size=(len(truth),2))
    return [{"time_s":format(t["time_s"],".15g"),"vehicle_id":t["vehicle_id"],
             "gps_x_m":format(t["x_m"]+float(n[0]),".15g"),"gps_y_m":format(t["y_m"]+float(n[1]),".15g")}
            for t,n in zip(truth,noise)]


def segment_distance(point: tuple[float,float], a: tuple[float,float], b: tuple[float,float]) -> float:
    dx,dy=b[0]-a[0],b[1]-a[1];den=dx*dx+dy*dy
    u=max(0.,min(1.,((point[0]-a[0])*dx+(point[1]-a[1])*dy)/den)) if den else 0.
    return math.hypot(point[0]-a[0]-u*dx,point[1]-a[1]-u*dy)


class Corridor:
    """Compiled passenger-lane centerlines; never use assumed unshifted grid Y."""
    def __init__(self, network: Path, lanes: list[str]):
        import sumolib
        net=sumolib.net.readNet(str(network));self.parts=[];self.total=0.
        previous=None
        for name in lanes:
            lane=net.getLane(name)
            if not lane.allows("passenger"):raise ValueError("False corridor forbids passenger vehicles")
            if previous is not None and not previous.getEdge().getConnections(lane.getEdge()):raise ValueError("False corridor disconnected")
            shape=lane.getShape();length=sum(math.dist(a,b) for a,b in zip(shape,shape[1:]))
            if length<=0:raise ValueError("Empty corridor lane")
            self.parts.append((name,shape,length));self.total+=length;previous=lane

    def position(self, progress: float) -> tuple[float,float,str,bool]:
        clamped=progress<0 or progress>self.total;remaining=max(0.,min(self.total,progress))
        for name,shape,length in self.parts:
            if remaining<=length:
                for a,b in zip(shape,shape[1:]):
                    distance=math.dist(a,b)
                    if remaining<=distance:
                        f=remaining/distance
                        return a[0]+f*(b[0]-a[0]),a[1]+f*(b[1]-a[1]),name,clamped
                    remaining-=distance
                return shape[-1][0],shape[-1][1],name,clamped
            remaining-=length
        name,shape,_=self.parts[-1];return shape[-1][0],shape[-1][1],name,clamped

    def distance(self, x: float, y: float) -> float:
        return min(segment_distance((x,y),a,b) for _,shape,_ in self.parts for a,b in zip(shape,shape[1:]))


def observations(truth: list[dict], normal: list[dict], condition: str, settings: dict,
                 attack_seed: int, corridor: Corridor, cfg: dict) -> tuple[list[dict],list[dict],list[dict],list[dict],dict]:
    """Modify observations only; truth/normal are never mutated or exposed as inputs."""
    onset=float(settings["onset_s"]);offset=onset+float(settings["duration_s"])
    active_indices=[i for i,t in enumerate(truth) if condition!="normal" and onset<=t["time_s"]<offset]
    if condition!="normal" and not active_indices:raise ValueError("Attack outside sampled trip")
    start_distance=truth[active_indices[0]]["distance_m"] if active_indices else 0.
    start_offset=float(np.random.default_rng(attack_seed).uniform(settings.get("start_offset_min_m",0),settings.get("start_offset_max_m",0))) if condition=="map_valid" else 0.
    delivered=[];labels=[];continuity=[];maprows=[];magnitudes=[];previous_active=False
    for index,(source,clean) in enumerate(zip(truth,normal)):
        time=source["time_s"];active=condition!="normal" and onset<=time<offset
        gx,gy=float(clean["gps_x_m"]),float(clean["gps_y_m"]);lane="";clamped=False
        if active:
            if condition in ["offset","jump"]:dx,dy=vector(float(settings["magnitude_m"]),float(settings["direction_deg"]));gx+=dx;gy+=dy
            elif condition=="drift":
                magnitude=min(float(settings["rate_mps"])*(time-onset+cfg["step_s"]),float(settings["max_displacement_m"]))
                dx,dy=vector(magnitude,float(settings["direction_deg"]));gx+=dx;gy+=dy
            elif condition=="map_valid":
                # Privileged attacker generator only; the delivered CSV has no truth.
                # Retain longitudinal GPS error, suppress lateral error to stay on lane.
                progress=start_offset+source["distance_m"]-start_distance+(float(clean["gps_x_m"])-source["x_m"])
                gx,gy,lane,clamped=corridor.position(progress)
            else:raise ValueError("Unknown observation condition")
        delivered.append({**clean,"gps_x_m":format(gx,".15g"),"gps_y_m":format(gy,".15g")})
        dx,dy=gx-float(clean["gps_x_m"]),gy-float(clean["gps_y_m"]);magnitude=math.hypot(dx,dy)
        labels.append({"time_s":clean["time_s"],"vehicle_id":clean["vehicle_id"],"condition":condition,"attack_active":int(active),
                       "onset_s":onset,"offset_exclusive_s":offset,"applied_displacement_m":magnitude,
                       "configured_direction_deg":settings.get("direction_deg",""),
                       "applied_bearing_deg":(math.degrees(math.atan2(dx,dy))%360) if active and magnitude else ""})
        if active:magnitudes.append(magnitude)
        if condition=="map_valid" and active:
            distance=corridor.distance(float(delivered[-1]["gps_x_m"]),float(delivered[-1]["gps_y_m"]))
            maprows.append({"time_s":time,"intended_lane":lane,"corridor_distance_m":distance,"clamped":int(clamped),"valid":distance<=cfg["map_tolerance_m"]})
        if index:
            prior=delivered[-2];dt=time-float(prior["time_s"])
            jump=math.hypot(gx-float(prior["gps_x_m"]),gy-float(prior["gps_y_m"]))
            normal_jump=math.hypot(float(clean["gps_x_m"])-float(normal[index-1]["gps_x_m"]),float(clean["gps_y_m"])-float(normal[index-1]["gps_y_m"]))
            continuity.append({"time_s":time,"previous_time_s":float(prior["time_s"]),"displacement_m":jump,"implied_speed_mps":jump/dt,
                               "normal_displacement_m":normal_jump,"boundary":int(active!=previous_active),
                               "attack_active":int(active),"teleport_like":int(jump/dt>cfg["artifact_threshold_mps"])})
        previous_active=active
    if maprows and not all(r["valid"] for r in maprows):raise ValueError("False location off intended corridor")
    summary={"condition":condition,"samples":len(delivered),"affected_samples":len(active_indices),"onset_s":onset,"offset_exclusive_s":offset,
             "min_applied_displacement_m":min(magnitudes,default=0),"max_applied_displacement_m":max(magnitudes,default=0),
             "boundary_transitions":sum(r["boundary"] for r in continuity),"teleport_like_steps":sum(r["teleport_like"] for r in continuity),
             "teleport_like_boundary_steps":sum(r["teleport_like"] and r["boundary"] for r in continuity),
             "max_implied_speed_mps":max((r["implied_speed_mps"] for r in continuity),default=0),
             "map_active_validated":len(maprows),"map_failures":sum(not r["valid"] for r in maprows),"map_clamped_samples":sum(r["clamped"] for r in maprows),
             "map_start_offset_m":start_offset if condition=="map_valid" else ""}
    return delivered,labels,continuity,maprows,summary


def run(config: Path, run_id: str) -> Path:
    cfg=yaml.safe_load(config.read_text());source=ROOT/cfg["source_phase2_run"]
    if json.loads((source/"validation.json").read_text())["successful_trips"]!=30:raise ValueError("Source Phase 2 not validated")
    physical=read_csv(source/"route_metrics.csv")
    if len(physical)!=30 or len({(r["traffic_profile"],r["route_id"]) for r in physical})!=30:raise ValueError("Expected 30 distinct physical cases")
    if not run_id or any(not(c.isalnum() or c in "-_") for c in run_id):raise ValueError("Invalid run ID")
    out=ROOT/"reports/m10/phase3"/run_id
    if out.exists():raise FileExistsError(out)
    corridor=Corridor(ROOT/"sumo/m10/m10.net.xml",cfg["map_corridor_lanes"])
    protected=snapshot(ROOT,out);create_run_directory(out.parent,run_id)
    write_json(out/"protected_before.json",protected);write_json(out/"config_snapshot.json",cfg)
    summaries=[];boundaries=[];provenance=[]
    try:
        for row in sorted(physical,key=lambda r:(r["traffic_profile"],r["route_id"])):
            profile,route=row["traffic_profile"],row["route_id"];identity=f"{profile}__{route}";directory=out/identity;directory.mkdir()
            original=source/profile/route;truth=load_truth(original,cfg["step_s"])
            gps_seed=seed_for(cfg["gps_seed_base"],identity);normal=normal_gps(truth,cfg["gps_noise_std_m_per_axis"],gps_seed)
            csv_new(directory/"truth.csv",truth);csv_new(directory/"gps_normal.csv",normal,GPS_FIELDS);write_json(directory/"physical_metrics.json",row)
            hashes={p.relative_to(ROOT).as_posix():sha(p) for p in [original/"battery.xml",original/"telemetry.csv",original/"summary.json",source/profile/"traffic.rou.xml",ROOT/"sumo/m10/m10.net.xml"]}
            prov={"case":identity,"coordinates":"SUMO local x/y meters; not longitude/latitude","simulation_seed":int(row["simulation_seed"]),
                  "traffic_seed":int(row["traffic_seed"]),"gps_seed":gps_seed,"source_hashes":hashes,
                  "truth_clock":"native battery output t; matching telemetry time is t + step_s",
                  "battery_terminal_gap_s":float(row["battery_terminal_gap_s"]),"new_simulations":0}
            truth_hash=sha(directory/"truth.csv");physical_hash=sha(directory/"physical_metrics.json")
            for condition,settings in cfg["conditions"].items():
                attack_seed=seed_for(cfg["attack_seed_base"],identity,condition)
                delivered,labels,continuity,maprows,summary=observations(truth,normal,condition,settings,attack_seed,corridor,cfg)
                target=directory/condition;target.mkdir()
                csv_new(target/"gps_delivered.csv",delivered,GPS_FIELDS);csv_new(target/"attack_labels.csv",labels);csv_new(target/"continuity.csv",continuity)
                if maprows:csv_new(target/"map_validity.csv",maprows)
                summary={"case":identity,"traffic_profile":profile,"route_id":route,**summary,"gps_seed":gps_seed,"attack_seed":attack_seed,
                         "attack_seed_used":condition=="map_valid","truth_sha256":truth_hash,"physical_metrics_sha256":physical_hash,
                         "coordinate_units":"meters","source_simulation_seed":row["simulation_seed"],"source_traffic_seed":row["traffic_seed"]}
                write_json(target/"metadata.json",{**summary,"settings":settings,"gps_noise_std_m_per_axis":cfg["gps_noise_std_m_per_axis"]})
                summaries.append(summary);boundaries.extend({"case":identity,"condition":condition,**r} for r in continuity if r["boundary"])
            write_json(directory/"provenance.json",prov);provenance.append(prov)
            print(f"{identity}: reused {len(truth)} aligned truth samples; generated five conditions",flush=True)
        csv_new(out/"observation_summary.csv",summaries);csv_new(out/"boundary_events.csv",boundaries);csv_new(out/"physical_outcomes.csv",physical)
        write_json(out/"source_provenance.json",provenance)
        write_json(out/"validation.json",{"physical_cases":30,"observation_cases":len(summaries),"new_sumo_runs":0,
                                         "total_observations":sum(r["samples"] for r in summaries),"map_failures":sum(r["map_failures"] for r in summaries),
                                         "failures":[],"terminal_energy_limitation":"One-second gap preserved; no synthesized arrival state"})
    finally:
        after=snapshot(ROOT,out);changed=[p for p,h in protected.items() if after.get(p)!=h]
        write_json(out/"preservation_check.json",{"protected_count":len(protected),"changed_or_missing":changed})
        if changed:raise RuntimeError(f"Protected files changed: {changed}")
    return out


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--config",type=Path,default=ROOT/"config/m10_phase3.yaml");parser.add_argument("--run-id",required=True)
    args=parser.parse_args();print(run(args.config,args.run_id))


if __name__=="__main__":main()
