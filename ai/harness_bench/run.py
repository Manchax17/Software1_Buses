"""Compare the original endpoint, archived D and the local harness on new scenes."""

import argparse
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import statistics
import subprocess
from time import perf_counter
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler, Request
from zoneinfo import ZoneInfo

SCENES = Path(__file__).with_name("scenes.jsonl")
BOGOTA = ZoneInfo("America/Bogota")
CONTROL = "b6bfd00"
OPEN = build_opener(ProxyHandler({}))
FIELDS = ("fecha", "desde", "hasta", "presupuesto", "minimo")


def request(url, payload=None):
    req = Request(url, data=json.dumps(payload).encode() if payload is not None else None,
                  headers={"Content-Type": "application/json"})
    try:
        with OPEN.open(req, timeout=18) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


def expect(scene, reference):
    origin, destination = (("Cúcuta", "Pamplona") if scene.get("route") == "reverse" else ("Pamplona", "Cúcuta"))
    return {"action": scene.get("action", "viajes"), "pending": scene.get("pending", []),
            "plan": {"origen": origin, "destino": destination,
                     "fecha": (reference + timedelta(days=scene["relative"])).isoformat() if "relative" in scene else scene.get("date"),
                     "desde": scene.get("lower"), "hasta": scene.get("upper"), "presupuesto": scene.get("cap"),
                     "minimo": max(scene.get("group_size", 1), scene.get("seats", 1))}}


def ids_for(rows, plan):
    selected = []
    for row in rows:
        start = datetime.fromisoformat(row["fecha_hora_salida"]).astimezone(BOGOTA)
        minute = start.strftime("%H:%M")
        if ((row["origen"], row["destino"]) == (plan["origen"], plan["destino"])
                and (not plan["fecha"] or start.date().isoformat() == plan["fecha"])
                and (not plan["desde"] or minute >= plan["desde"]) and (not plan["hasta"] or minute <= plan["hasta"])
                and (plan["presupuesto"] is None or Decimal(row["tarifa_base"]) <= plan["presupuesto"])
                and row["sillas_disponibles"] >= plan["minimo"]):
            selected.append(row["id_viaje"])
    return selected[:8]


def measure():
    sample = {}
    for key, command in {
        "ollama_rss_mib": ["ps", "-C", "ollama", "-o", "rss="],
        "gpu_used_mib": ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
    }.items():
        try:
            process = subprocess.run(command, text=True, capture_output=True, timeout=3)
            sample[key] = round(sum(map(int, process.stdout.split())) / (1024 if key == "ollama_rss_mib" else 1), 2) if process.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired, ValueError):
            sample[key] = None
    return sample


def replay_control(root, scenes, reference):
    revision = subprocess.check_output(["git", "-C", str(root), "rev-parse", CONTROL], text=True).strip()
    subprocess.run(["git", "-C", str(root), "diff", "--quiet", revision, "--", "ai", "backend/src/asistente"], check=True)
    script = '''import json, resource, sys, time
from ai.diagnostics.deterministic import infer
entries = []
for scene in json.load(sys.stdin):
    turns = scene['turns']
    started = time.perf_counter()
    actions = []
    for i, query in enumerate(turns):
        try:
            intent, evidence = infer(dict(consulta=query, historial=turns[max(i-3,0):i], fecha_referencia=sys.argv[1]))
            actions.append(dict(intent=intent, evidence=evidence))
        except (ValueError, TypeError):
            actions.append(dict(intent=None))
    entries.append(dict(transcript=actions, ms=round(1000*(time.perf_counter()-started),3), rss=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2)))
print(json.dumps(entries, ensure_ascii=False))'''
    result = subprocess.run(["env", "PYTHONPATH=backend/src", "PYTHONDONTWRITEBYTECODE=1", "python3", "-c", script,
                             reference.isoformat()], cwd=root, input=json.dumps(scenes), text=True,
                            capture_output=True, check=True, timeout=15)
    return revision, json.loads(result.stdout)


def d_observation(result, fixture):
    value = result["transcript"][-1]
    p = value["intent"]
    final = {"status": 200 if p else 503, "action": "error", "ids": [], "plan": {}, "pending": []}
    if p:
        final["action"] = p["intencion"]
        if p["intencion"] in {"buscar_viajes", "consultar_horarios", "consultar_disponibilidad", "consultar_tarifas"}:
            if p["llegada_desde"] or p["llegada_hasta"]:
                final.update(action="aclaracion", pending=["llegada"], limitation="arrival_not_in_public_service")
            else:
                final["action"] = "viajes"
                final["plan"] = {key: p[key] for key in ("origen", "destino", "fecha", "desde", "hasta")} | {
                    "presupuesto": p["tarifa_maxima_cop"], "minimo": p["pasajeros"] or 1}
                final["ids"] = ids_for(fixture, final["plan"])
        else:
            final["pending"] = p["faltantes"]
    return final


def web_observation(api, scene, arm):
    state = None
    observed = []
    wall = 0
    for i, turn in enumerate(scene["turns"]):
        payload = {"consulta": turn, "diagnostico": True}
        endpoint = "/api/asistente/consulta"
        if arm == "harness":
            endpoint = "/api/asistente/harness/consulta"
            payload["estado"] = state
        else:
            payload["historial"] = scene["turns"][max(i-3, 0):i]
        start = perf_counter()
        status, response = request(api + endpoint, payload)
        elapsed = 1000 * (perf_counter() - start)
        wall += elapsed
        detail = response.get("detail")
        trace = (response.get("diagnostico") or (detail.get("diagnostico") if isinstance(detail, dict) else None) or {})
        state = response.get("estado")
        rows = response.get("viajes", [])
        if arm == "harness":
            plan = (state or {}).get("plan", {})
            plan = {key: (value[:5] if key in {"desde", "hasta"} and value else value) for key, value in plan.items()}
            plan["minimo"] = max(plan.get("grupo") or 1, plan.get("cupo") or 1)
            pending = list((state or {}).get("pendientes", {}))
            calls = trace.get("inferencias", 0) if trace else None
        else:
            mem = trace.get("filtros_memoria") or {}
            route = {k: rows[0][k] for k in ("origen", "destino")} if rows else {}
            plan = route | {"fecha": (trace.get("consulta_bd") or {}).get("fecha"), "desde": mem.get("desde"),
                            "hasta": mem.get("hasta"), "minimo": mem.get("pasajeros_minimos"), "presupuesto": mem.get("tarifa_maxima_cop")}
            msg = response.get("mensaje", "")
            pending = [field for field, text in {"origen": "ciudad de salida", "destino": "ciudad de llegada", "fecha": "la fecha",
                                                  "horario": "la hora", "grupo": "cuántas personas", "presupuesto": "el presupuesto"}.items() if text in msg]
            calls = int(trace.get("salida") != "no_aplica") if trace else None
        observed.append({"status": status, "action": response.get("tipo", "error"), "ids": [r["id_viaje"] for r in rows],
                         "plan": plan, "pending": pending, "trace": trace, "inferences": calls, "ms": round(elapsed, 3)})
    return observed, round(wall, 3)


def score(observation, expected, expected_ids):
    actual = observation["action"]
    action = expected["action"]
    correct = actual == action
    lost = []
    if action == "viajes" and actual == "viajes":
        lost = [key for key in FIELDS if observation["plan"].get(key) != expected["plan"][key]]
        lost += [key for key in ("origen", "destino") if observation["plan"].get(key) not in (None, expected["plan"][key])]
        if "group_size" in expected:
            roles = observation["plan"]
            lost += ["grupo"] if roles.get("grupo") != expected["group_size"] else []
        correct = correct and not lost and observation["ids"] == expected_ids
    elif action == "aclaracion" and actual == "aclaracion":
        correct = set(expected["pending"]) == set(observation["pending"])
    return {"succeeded": correct, "filter_mismatch": lost,
            "search_should_not_run": actual == "viajes" and action != "viajes",
            "wrongly_blocked": action == "viajes" and actual == "aclaracion",
            "correct_clarification": action == actual == "aclaracion" and correct}


def summarize(rows):
    values = sorted(r["ms"] for r in rows)
    counters = Counter(r["final"]["action"] for r in rows)
    calls = [row["inferences"] for row in rows if row["inferences"] is not None]
    memory = {key: max(v) for key in ("ollama_rss_mib", "gpu_used_mib", "d_rss_mib")
              if (v := [row["mem"][key] for row in rows if row["mem"].get(key) is not None])}
    traces = [row["final"].get("trace", {}) for row in rows]
    return {"cases": len(rows), **{key: sum(bool(row["score"][key]) for row in rows) for key in rows[0]["score"]},
            "actions": counters, "p50_ms": round(statistics.median(values), 3), "p95_ms": values[(95*len(values)+99)//100-1],
            "inferences": sum(calls), "unknown_inference_counts": len(rows)-len(calls), "sampled_max": memory,
            "visible_intent_proposed": sum(bool(t.get("intencion_propuesta") or t.get("clasificacion")) for t in traces),
            "tool_searches": sum("buscar_viajes" in t.get("herramientas", []) or bool(t.get("consulta_bd")) for t in traces)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", required=True, help="Loopback lab URL (e.g. http://127.0.0.1:8013)")
    parser.add_argument("--control-root", type=Path, required=True, help="Unmodified extraction-diagnosis checkout")
    parser.add_argument("--output", type=Path, required=True, help="New report directory")
    args = parser.parse_args()
    address = urlsplit(args.api)
    if address.scheme != "http" or address.hostname != "127.0.0.1" or address.path or address.query or address.fragment or address.username:
        parser.error("The benchmark only accepts the running loopback lab URL")
    raw = SCENES.read_bytes()
    scenes = [json.loads(line) for line in raw.splitlines()]
    if len({row["id"] for row in scenes}) != 40 or sorted(Counter(row["group"] for row in scenes).values()) != [4]*10:
        parser.error("The new independent set must contain 40 unique cases in ten groups")
    reference = datetime.now(BOGOTA).date()
    if not date(2026, 12, 1) <= reference < date(2026, 12, 15):
        parser.error("This December seed experiment needs the original reference period; do not replay it as a current live comparison")
    args.output.mkdir()
    status, raw_fixture = request(args.api + "/api/viajes")
    assert status == 200 and raw_fixture, "Need the seeded PostgreSQL public search"
    fixture_keys = ("id_viaje", "origen", "destino", "fecha_hora_salida", "tarifa_base", "sillas_disponibles")
    fixture = [{key: row[key] for key in fixture_keys} for row in raw_fixture if {row["origen"], row["destino"]} == {"Pamplona", "Cúcuta"}]
    assert len(fixture) > 8
    (args.output / "fixture.json").write_text(json.dumps(fixture, ensure_ascii=False, indent=2)+"\n")
    expected = [expect(scene, reference) for scene in scenes]
    oracle = [ids_for(fixture, row["plan"]) if row["action"] == "viajes" else [] for row in expected]
    (args.output / "oracle.json").write_text(json.dumps(dict(reference=reference.isoformat(), scenes_sha256=sha256(raw).hexdigest(),
        cases=[dict(id=scene["id"], expected=item, ids=ids) for scene, item, ids in zip(scenes, expected, oracle)]), ensure_ascii=False, indent=2)+"\n")
    revision, control = replay_control(args.control_root, scenes, reference)
    totals = {}
    print(f"Frozen oracle, 40 scenes, reference={reference}, D={revision}", flush=True)
    for arm in ("deterministic", "original", "harness"):
        rows = []
        with (args.output / f"{arm}.jsonl").open("x") as stream:
            for i, (scene, item, ids) in enumerate(zip(scenes, expected, oracle)):
                if arm == "deterministic":
                    record = control[i]
                    final = d_observation(record, fixture)
                    turns, wall, calls, mem = record["transcript"], record["ms"], 0, {"d_rss_mib": record["rss"]}
                else:
                    turns, wall = web_observation(args.api, scene, arm)
                    final = turns[-1]
                    calls = None if any(turn["inferences"] is None for turn in turns) else sum(turn["inferences"] for turn in turns)
                    mem = measure()
                result = dict(id=scene["id"], group=scene["group"], final=final, turns=turns, ms=wall, inferences=calls,
                              mem=mem, score=score(final, item, ids))
                rows.append(result)
                stream.write(json.dumps(result, ensure_ascii=False)+"\n")
                stream.flush()
        totals[arm] = summarize(rows)
        print(arm, json.dumps(totals[arm], ensure_ascii=False), flush=True)
    (args.output / "summary.json").write_text(json.dumps(dict(control_revision=revision, results=totals), ensure_ascii=False, indent=2)+"\n")


if __name__ == "__main__":
    main()
