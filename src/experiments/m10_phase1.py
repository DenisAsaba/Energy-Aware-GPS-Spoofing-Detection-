"""Isolated normal-EV route validation; no GPS, detector, or policy experiment."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

import yaml

ROOT = Path(__file__).resolve().parents[2]


def write_xml(path: Path, root: ET.Element) -> None:
    """Create an XML file exclusively, never replace an existing artifact."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(root)
    with path.open("xb") as stream:
        ET.ElementTree(root).write(stream, encoding="utf-8", xml_declaration=True)


def write_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2)


def node(x: int, y: int) -> str:
    return f"n{x}_{y}"


def edge(a: tuple[int, int], b: tuple[int, int]) -> str:
    return f"{node(*a)}__{node(*b)}"


def route_inventory() -> list[dict]:
    """Choose ten deterministic, node-simple paths of 4/6/8/10 grid edges."""
    result = []
    for length, number, category in [(4, 1, "short"), (6, 3, "medium"),
                                      (8, 3, "long"), (10, 3, "long")]:
        candidates = []

        def visit(path: list[tuple[int, int]]) -> None:
            current = path[-1]
            remaining = length - (len(path) - 1)
            if abs(4-current[0]) + abs(2-current[1]) > remaining:
                return
            if current == (4, 2):
                if remaining == 0:
                    candidates.append(path)
                return
            if remaining <= 0 or len(candidates) >= number:
                return
            x, y = current
            for nxt in [(x+1, y), (x, y+1), (x, y-1), (x-1, y)]:
                if 0 <= nxt[0] < 5 and 0 <= nxt[1] < 5 and nxt not in path:
                    visit(path + [nxt])

        visit([(0, 2)])
        if len(candidates) < number:
            raise ValueError("Insufficient simple route alternatives")
        for path in candidates[:number]:
            edges = ["origin_approach"] + [edge(a,b) for a,b in zip(path,path[1:])] + ["destination_exit"]
            result.append({"route_id": f"m10_route_{len(result)+1:02d}",
                           "category": category, "grid_edge_count": length,
                           "nodes": [node(*p) for p in path], "edges": edges})
    return result


def build_inputs(cfg: dict, directory: Path) -> list[dict]:
    """Write new M10-only inputs and compile netconvert's static signal plans."""
    directory.mkdir(parents=True, exist_ok=False)
    write_json(directory/"build_config.json",cfg)
    nodes, edges = ET.Element("nodes"), ET.Element("edges")
    for x in range(5):
        for y in range(5):
            ET.SubElement(nodes,"node",id=node(x,y),x=str(x*cfg["block_m"]),
                          y=str(y*cfg["block_m"]),type="traffic_light" if node(x,y) in cfg["signals"] else "priority")
            for dx,dy in [(1,0),(-1,0),(0,1),(0,-1)]:
                xx,yy=x+dx,y+dy
                if 0 <= xx < 5 and 0 <= yy < 5:
                    speed=cfg["horizontal_speed_mps"] if dx else cfg["vertical_speed_mps"]
                    ET.SubElement(edges,"edge",id=edge((x,y),(xx,yy)),
                                  **{"from":node(x,y),"to":node(xx,yy),"numLanes":"1","speed":str(speed),"allow":"passenger"})
    ET.SubElement(nodes,"node",id="origin",x=str(-cfg["block_m"]),y=str(2*cfg["block_m"]),type="dead_end")
    ET.SubElement(nodes,"node",id="destination",x=str(5*cfg["block_m"]),y=str(2*cfg["block_m"]),type="dead_end")
    for name,frm,to in [("origin_approach","origin",node(0,2)),("destination_exit",node(4,2),"destination")]:
        ET.SubElement(edges,"edge",id=name,**{"from":frm,"to":to,"numLanes":"1","speed":str(cfg["horizontal_speed_mps"]),"allow":"passenger"})
    write_xml(directory/"m10.nod.xml",nodes);write_xml(directory/"m10.edg.xml",edges)
    binary=shutil.which("netconvert")
    if not binary:
        raise RuntimeError("netconvert is unavailable on PATH")
    cmd=[binary,"--node-files",str(directory/"m10.nod.xml"),"--edge-files",str(directory/"m10.edg.xml"),
         "--output-file",str(directory/"m10.net.xml"),"--no-turnarounds","true",
         "--tls.default-type","static","--tls.green.time",str(cfg["signal_green_s"]),"--tls.yellow.time","3"]
    proc=subprocess.run(cmd,capture_output=True,text=True)
    write_json(directory/"netconvert_command.json",{"argv":cmd,"stdout":proc.stdout,"stderr":proc.stderr,"returncode":proc.returncode})
    if proc.returncode:
        raise RuntimeError(proc.stderr)
    routes=route_inventory();root=ET.Element("routes")
    vehicle=ET.SubElement(root,"vType",id="m10_ev",vClass="passenger",accel="2.0",decel="4.5",maxSpeed="13.89",length="5.0",mass="1500",sigma="0",speedDev="0",emissionClass="Energy/unknown")
    # Reviewed M7 numerical values; current SUMO energy-model parameter names.
    params={"has.battery.device":"true","device.battery.capacity":"50000",
            "device.battery.maximumChargeRate":"100000","frontSurfaceArea":"2.2",
            "airDragCoefficient":"0.29","rotatingMass":"0.01","radialDragCoefficient":"0.5",
            "rollDragCoefficient":"0.01","constantPowerIntake":"100"}
    for key,value in params.items():ET.SubElement(vehicle,"param",key=key,value=value)
    for route in routes:ET.SubElement(root,"route",id=route["route_id"],edges=" ".join(route["edges"]))
    ev=ET.SubElement(root,"vehicle",id="m10_ev_001",type="m10_ev",route=routes[0]["route_id"],depart="0",departPos="0",arrivalPos="max")
    ET.SubElement(ev,"param",key="device.battery.chargeLevel",value="25000")
    write_xml(directory/"m10.rou.xml",root)
    configuration=ET.Element("configuration");inputs=ET.SubElement(configuration,"input")
    ET.SubElement(inputs,"net-file",value="m10.net.xml");ET.SubElement(inputs,"route-files",value="m10.rou.xml")
    timing=ET.SubElement(configuration,"time")
    for key,value in [("begin",0),("end",cfg["end_s"]),("step-length",cfg["step_s"])]:ET.SubElement(timing,key,value=str(value))
    write_xml(directory/"m10.sumocfg",configuration)
    write_json(directory/"route_inventory.json",routes)
    return routes


def validate_network(network: Path, routes: list[dict]) -> dict:
    """Validate lane permissions, actual SUMO connections, endpoints and signals."""
    import sumolib
    net=sumolib.net.readNet(str(network),withInternal=True)
    if len(routes)<10 or len({tuple(r["edges"]) for r in routes})!=len(routes):
        raise ValueError("At least ten unique routes required")
    endpoints={(r["edges"][0],r["edges"][-1]) for r in routes}
    if endpoints!={("origin_approach","destination_exit")}:
        raise ValueError("Routes must share exact origin/destination edges")
    for route in routes:
        sequence=[net.getEdge(e) for e in route["edges"]]
        if any(not e.allows("passenger") for e in sequence):raise ValueError("Passenger forbidden")
        for a,b in zip(sequence,sequence[1:]):
            connections=a.getConnections(b)
            if not any(c.getFromLane().allows("passenger") and c.getToLane().allows("passenger") for c in connections):
                raise ValueError(f"Illegal connection {a.getID()} -> {b.getID()}")
        route["external_lane_length_m"]=sum(e.getLength() for e in sequence)
    xml=ET.parse(network).getroot();signals=xml.findall("tlLogic")
    if not signals:raise ValueError("No compiled signal programs")
    for signal in signals:
        indices=[int(c.get("linkIndex")) for c in xml.findall("connection") if c.get("tl")==signal.get("id")]
        size=max(indices)+1
        if not signal.findall("phase") or any(len(p.get("state",""))!=size or float(p.get("duration","0"))<=0 for p in signal.findall("phase")):
            raise ValueError("Invalid signal program")
    return {"validated_routes":len(routes),"grid_intersections":sum(1 for j in xml.findall("junction") if j.get("id","").startswith("n") and j.get("type")!="internal"),"signal_programs":len(signals),"shared_edges":list(next(iter(endpoints)))}


def snapshot(root: Path, exclude: Path) -> dict[str,str]:
    """Hash existing non-Git files; compare the current workspace, not old manifests."""
    result = {}
    for directory, dirs, files in os.walk(root):
        base = Path(directory)
        dirs[:] = [name for name in dirs if name != ".git" and
                   not (base/name).is_relative_to(exclude)]
        for name in files:
            path = base/name
            result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def simulate(cfg: dict, inputs: Path, route: dict, directory: Path) -> dict:
    """Run a fresh isolated SUMO process via TraCI, retaining full-trip outputs."""
    import traci
    directory.mkdir(exist_ok=False)
    route_xml=ET.parse(inputs/"m10.rou.xml").getroot();route_xml.find("vehicle").set("route",route["route_id"])
    write_xml(directory/"vehicle.rou.xml",route_xml)
    command=[shutil.which("sumo") or "sumo","-n",str(inputs/"m10.net.xml"),"-r",str(directory/"vehicle.rou.xml"),
             "--seed",str(cfg["seed"]),"--step-length",str(cfg["step_s"]),"--end",str(cfg["end_s"]),
             "--tripinfo-output",str(directory/"tripinfo.xml"),"--tripinfo-output.write-unfinished","true",
             "--battery-output",str(directory/"battery.xml"),"--device.battery.probability","1",
             "--precision","10","--no-step-log","true","--duration-log.disable","true",
             "--log",str(directory/"sumo.log"),"--time-to-teleport","-1"]
    rows=[];arrived=False;teleports=0;actual_edges=[]
    traci.start(command)
    try:
        while traci.simulation.getMinExpectedNumber()>0 and traci.simulation.getTime()<cfg["end_s"]:
            traci.simulationStep();teleports+=len(traci.simulation.getStartingTeleportIDList())
            arrived=arrived or "m10_ev_001" in traci.simulation.getArrivedIDList()
            if "m10_ev_001" not in traci.vehicle.getIDList():continue
            road=traci.vehicle.getRoadID("m10_ev_001")
            if road and not road.startswith(":") and (not actual_edges or actual_edges[-1]!=road):actual_edges.append(road)
            values={}
            for name in ["totalEnergyConsumed","totalEnergyRegenerated","chargeLevel","capacity"]:
                try:
                    value=float(traci.vehicle.getParameter("m10_ev_001","device.battery."+name))
                    values[name]=value if math.isfinite(value) else None
                except (traci.exceptions.TraCIException,ValueError):values[name]=None
            rows.append({"time_s":traci.simulation.getTime(),"road_id":road,"distance_m":traci.vehicle.getDistance("m10_ev_001"),"speed_mps":traci.vehicle.getSpeed("m10_ev_001"),**values})
    finally:traci.close()
    if not rows:raise RuntimeError("No EV telemetry")
    with (directory/"telemetry.csv").open("x",newline="",encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    trip=ET.parse(directory/"tripinfo.xml").getroot().find("tripinfo")
    if trip is None:raise RuntimeError("Missing tripinfo")
    battery=[v for t in ET.parse(directory/"battery.xml").getroot().findall("timestep") for v in t.findall("vehicle") if v.get("id")=="m10_ev_001"]
    consumed=sum(max(float(v.get("energyConsumed")),0) for v in battery) if battery else None
    regenerated=sum(max(-float(v.get("energyConsumed")),0) for v in battery) if battery else None
    net=consumed-regenerated if consumed is not None else None
    charge_drop=25000-float(battery[-1].get("actualBatteryCapacity")) if battery else None
    if net is not None and abs(net-charge_drop)>1e-5:raise RuntimeError("Battery energy balance mismatch")
    result={"route_id":route["route_id"],"category":route["category"],"grid_edge_count":route["grid_edge_count"],
            "arrived":arrived and float(trip.get("arrival"))>=0,"route_distance_m":float(trip.get("routeLength")),
            "travel_time_s":float(trip.get("duration")),"consumed_wh":consumed,"regenerated_wh":regenerated,"net_wh":net,
            "energy_scope":"SUMO battery-output emitted timesteps; terminal coverage checked against arrival time",
            "battery_last_time_s":float(ET.parse(directory/"battery.xml").getroot().findall("timestep")[-1].get("time")),
            "arrival_s":float(trip.get("arrival")),"teleports":teleports,"executed_sequence_matches":actual_edges==route["edges"],
            "last_sample_consumed_wh":rows[-1]["totalEnergyConsumed"],"last_sample_regenerated_wh":rows[-1]["totalEnergyRegenerated"]}
    write_json(directory/"summary.json",result)
    if not result["arrived"] or teleports or not result["executed_sequence_matches"]:raise RuntimeError(f"Route execution failed: {result}")
    return result


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config",type=Path,default=ROOT/"config/m10_phase1.yaml")
    parser.add_argument("--run-id",required=True)
    args=parser.parse_args()
    if not args.run_id or any(not(c.isalnum() or c in "-_") for c in args.run_id):raise ValueError("Invalid run ID")
    cfg=yaml.safe_load(args.config.read_text());out=ROOT/"reports/m10"/args.run_id
    if out.exists():raise FileExistsError(out)
    protected=snapshot(ROOT,ROOT/"reports/m10")
    out.mkdir(parents=True,exist_ok=False);write_json(out/"protected_before.json",protected);write_json(out/"config_snapshot.json",cfg)
    inputs=ROOT/"sumo/m10"
    if inputs.exists():
        if json.loads((inputs/"build_config.json").read_text())!=cfg:
            raise ValueError("Existing M10 build differs; refusing to modify it")
        routes=json.loads((inputs/"route_inventory.json").read_text())
    else:
        routes=build_inputs(cfg,inputs)
    validation=validate_network(inputs/"m10.net.xml",routes);write_json(out/"network_validation.json",validation);write_json(out/"route_inventory.json",routes)
    results=[simulate(cfg,inputs,route,out/route["route_id"]) for route in routes]
    with (out/"route_metrics.csv").open("x",newline="",encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(results[0]));writer.writeheader();writer.writerows(results)
    after=snapshot(ROOT,ROOT/"reports/m10");changed=[p for p,h in protected.items() if after.get(p)!=h]
    write_json(out/"preservation_check.json",{"changed_or_missing_existing_files":changed,"protected_count":len(protected)})
    if changed:raise RuntimeError(f"Existing files changed: {changed}")
    write_json(out/"summary.json",{"validation":validation,"results":results,"sumo_version":subprocess.check_output([shutil.which("sumo"),"--version"],text=True).splitlines()[0]})
    print(json.dumps({"output":str(out),"validation":validation,"results":results},indent=2))


if __name__=="__main__":main()
