#!/usr/bin/env python3
"""Deriva de docs/01-requirements/vanaheim.yaml las secciones generadas de los PRD y la RTM.

El YAML es la fuente de verdad. Este script:
  1. valida la trazabilidad (IDs únicos, sin huérfanos hacia arriba, sin referencias rotas);
  2. reescribe la sección `rtm` del YAML (una fila por AC, con sus tareas e issues de Linear tomadas de
     docs/02-design/plan-construccion.yaml cuando existe);
  3. reescribe en cada PRD el bloque entre `<!-- generado:inicio -->` y `<!-- generado:fin -->`.

Uso: python tools/prd.py            (escribe)
     python tools/prd.py --comprobar (falla si algo cambiaría: para el CI)
"""
import re
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
YAML = RAIZ / "docs/01-requirements/vanaheim.yaml"
PLAN = RAIZ / "docs/02-design/plan-construccion.yaml"
ORDEN_CARRIL = {"verde": 0, "amarillo": 1, "rojo": 2}
PRD_POR_EPICA = {
    "EP-000": "vor.md",
    "EP-001": "vor.md",
    "EP-002": "acciones.md",
    "EP-004": "energia.md",
}
INI, FIN = "<!-- generado:inicio -->", "<!-- generado:fin -->"
TIPOS_AC = {"funcional", "error", "limite", "seguridad", "auditoria"}


def carga():
    return yaml.safe_load(YAML.read_text(encoding="utf-8"))


def valida(d):
    errores = []
    obj = {o["id"] for o in d["objetivos"]}
    epicas = {e["id"]: e for e in d["epicas"]}
    us = d["historias"]
    ac = [(u, a) for u in us for a in u["criterios"]]
    ids = [x["id"] for x in d["objetivos"] + d["epicas"] + us] + [a["id"] for _, a in ac]
    rnf = {r["id"] for r in d["seguridad"]["requisitos_seguridad"]} | {r["id"] for r in d["nfr"]}
    ids += sorted(rnf)
    for i in sorted({i for i in ids if ids.count(i) > 1}):
        errores.append(f"ID duplicado: {i}")
    for e in d["epicas"]:
        if not e["objetivos"] or not set(e["objetivos"]) <= obj:
            errores.append(f"{e['id']}: objetivos vacíos o rotos")
    for u in us:
        if u["epica"] not in epicas:
            errores.append(f"{u['id']}: épica {u['epica']} no existe")
        if not 5 <= len(u["criterios"]) <= 10:
            errores.append(f"{u['id']}: {len(u['criterios'])} AC (deben ser de 5 a 10)")
    for _, a in ac:
        if a["tipo"] not in TIPOS_AC:
            errores.append(f"{a['id']}: tipo {a['tipo']}")
    acs = {a["id"] for _, a in ac}
    seg = d["seguridad"]
    for m in seg["escenarios_abuso"]:
        if m["historia_afectada"] not in {u["id"] for u in us}:
            errores.append(f"{m['id']}: historia rota")
    for t in seg["threat_assessment_inicial"]:
        if t["requisito"] not in rnf:
            errores.append(f"{t['id']}: requisito {t['requisito']} no existe")
    for o in d["obligaciones_prueba"]:
        if o["ac"] not in acs:
            errores.append(f"obligación de {o['ac']}: AC no existe")
    for r in d["nfr"]:
        for x in r["ac"]:
            if x not in acs:
                errores.append(f"{r['id']}: AC {x} no existe")
    plan = carga_plan()
    if plan:
        en_plan = {r for i in plan["issues"] for r in i["contrato"]["refs"] if r.startswith("AC-")}
        for x in sorted(en_plan - acs):
            errores.append(f"plan de construcción: {x} no existe")
        for x in sorted(acs - en_plan):
            errores.append(f"plan de construcción: {x} sin tarea")
        for i in plan["issues"]:
            if not i.get("linear"):
                errores.append(f"plan de construcción: {i['ref_local']} sin issue de Linear")
    return errores


def carga_plan():
    """Plan de construcción (dimensionamiento-linear); None antes de cargarlo."""
    return yaml.safe_load(PLAN.read_text(encoding="utf-8")) if PLAN.exists() else None


def tareas_por_ac(plan):
    """AC -> tareas del plan que lo citan, en el orden del plan."""
    out = {}
    for i in (plan or {}).get("issues", []):
        for r in i["contrato"]["refs"]:
            if r.startswith("AC-"):
                out.setdefault(r, []).append(i)
    return out


def ac_de_rnf(d):
    """RNF -> AC que cita (en su texto o en su lista ac)."""
    out = {}
    for r in d["seguridad"]["requisitos_seguridad"]:
        citados = set(re.findall(r"AC-\d{3}", r["texto"]))
        for a, b in re.findall(r"AC-(\d{3}) a AC-(\d{3})", r["texto"]):
            citados |= {f"AC-{n:03d}" for n in range(int(a), int(b) + 1)}
        out[r["id"]] = citados
    for r in d["nfr"]:
        out[r["id"]] = set(r["ac"])
    return out


def rtm(d):
    epicas = {e["id"]: e for e in d["epicas"]}
    rnf_ac = ac_de_rnf(d)
    abuso = {}
    for m in d["seguridad"]["escenarios_abuso"]:
        abuso.setdefault(m["historia_afectada"], []).append(m["id"])
    obligacion = {o["ac"] for o in d["obligaciones_prueba"]}
    tareas = tareas_por_ac(carga_plan())
    filas = []
    for u in d["historias"]:
        for a in u["criterios"]:
            fila = {
                "ac": a["id"], "us": u["id"], "epica": u["epica"],
                "objetivos": epicas[u["epica"]]["objetivos"],
                "rnf": sorted(r for r, s in rnf_ac.items() if a["id"] in s),
                "abuso": abuso.get(u["id"], []),
                "obligacion_prueba": a["id"] in obligacion,
            }
            ts = tareas.get(a["id"], [])
            if ts:
                # Un AC puede repartirse entre tareas; el carril es el más estricto de ellas.
                fila["task"] = [t["ref_local"] for t in ts]
                fila["linear"] = [t["linear"] for t in ts]
                fila["carril"] = max((t["contrato"]["carril_riesgo"] for t in ts), key=ORDEN_CARRIL.get)
            fila["estado"] = "planificado"
            filas.append(fila)
    return filas


def escribe_rtm(filas):
    texto = YAML.read_text(encoding="utf-8")
    bloque = "rtm:\n" + "".join(
        "  - " + yaml.safe_dump(f, allow_unicode=True, default_flow_style=True, sort_keys=False, width=1000).strip() + "\n"
        for f in filas)
    if re.search(r"^rtm:\n", texto, re.M):
        texto = re.sub(r"^rtm:\n(?:  - .*\n)*", lambda _: bloque, texto, flags=re.M)
    else:
        texto = texto.rstrip("\n") + "\n\n# Generado por tools/prd.py: no editar a mano.\n" + bloque
    return texto


def mid(s):
    return s.replace("-", "_")


def comillas(s):
    return s.replace('"', "'").replace("\n", " ")


def seccion_epica(d, ep_ids):
    epicas = {e["id"]: e for e in d["epicas"]}
    us = [u for u in d["historias"] if u["epica"] in ep_ids]
    oblig = {o["ac"]: o for o in d["obligaciones_prueba"]}
    rnf_ac = ac_de_rnf(d)
    rnf_txt = {r["id"]: r for r in d["seguridad"]["requisitos_seguridad"] + d["nfr"]}
    l = ["_Sección generada desde `vanaheim.yaml` con `python tools/prd.py`: no editar a mano._", ""]
    for ep in ep_ids:
        e = epicas[ep]
        l += [f"### {ep} · {e['nombre']}", "", f"{e['descripcion']}. Objetivos: {', '.join(e['objetivos'])}. MoSCoW: {e['moscow']}.", ""]
        for u in [x for x in us if x["epica"] == ep]:
            l += [f"#### {u['id']} ({u['prioridad']})", "", f"{u['historia']} _Actor: {u['actor']}._", ""]
            for a in u["criterios"]:
                marca = " · **obligación de prueba**" if a["id"] in oblig else ""
                texto = a["texto"].strip()
                if a["formato"] == "gherkin":
                    l += [f"- <a id=\"{a['id']}\"></a>**{a['id']}** ({a['tipo']}){marca}", "", "  ```gherkin"]
                    l += ["  " + x for x in texto.split("\n")]
                    l += ["  ```", ""]
                else:
                    l += [f"- <a id=\"{a['id']}\"></a>**{a['id']}** ({a['tipo']}){marca}: {texto}", ""]
            dod = u.get("dod") or []
            l += ["**DoD:** el DoD base" + ("" if not dod else ", más: " + "; ".join(dod)) + ".", ""]
    # requisitos que tocan estas épicas
    acs = {a["id"] for u in us for a in u["criterios"]}
    rnfs = sorted(r for r, s in rnf_ac.items() if s & acs)
    if rnfs:
        l += ["### Requisitos no funcionales y de seguridad", "", "| ID | Requisito | ASVS | OWASP |", "|---|---|---|---|"]
        for r in rnfs:
            x = rnf_txt[r]
            l.append(f"| {r} | {x['texto']} | {x.get('asvs', '—')} | {x.get('owasp', '—')} |")
        l.append("")
    if any(a in oblig for a in acs):
        l += ["### Obligaciones de prueba", "", "| AC | Técnica | Fronteras críticas | Invariantes | Oráculo |", "|---|---|---|---|---|"]
        for a in sorted(acs & set(oblig)):
            o = oblig[a]
            fr = "; ".join(f"{v['nombre']}: " + ", ".join(str(x) for x in v["fronteras_criticas"]) for v in o["variables"])
            inv = "; ".join(o["invariantes"]) or "—"
            val = o["oraculo"]["validado_por"] or "**pendiente (CP-0.3)**"
            l.append(f"| {a} | {', '.join(o['tecnica'])} | {fr} | {inv} | {o['oraculo']['fuente']} (validado por: {val}) |")
        l.append("")
    # requirementDiagram: historias, RNF que las trazan y la verificación por AC
    l += ["### Trazabilidad", "", "```mermaid", "requirementDiagram", ""]
    for u in us:
        l += [f"functionalRequirement {mid(u['id'])} {{", f'  id: "{u["id"]}"', f'  text: "{comillas(u["historia"])[:110]}"',
              "  risk: medium", "  verifymethod: test", "}", ""]
    for r in rnfs:
        l += [f"designConstraint {mid(r)} {{", f'  id: "{r}"', f'  text: "{comillas(rnf_txt[r]["texto"])[:110]}"',
              "  risk: high", "  verifymethod: test", "}", ""]
    for u in us:
        ids = [a["id"] for a in u["criterios"]]
        l += [f"element pruebas_{mid(u['id'])} {{", f'  type: "pruebas de aceptación {ids[0]} a {ids[-1]}"', "}", ""]
    for u in us:
        l.append(f"pruebas_{mid(u['id'])} - verifies -> {mid(u['id'])}")
    for r in rnfs:
        for u in us:
            if {a["id"] for a in u["criterios"]} & rnf_ac[r]:
                l.append(f"{mid(r)} - traces -> {mid(u['id'])}")
    l += ["```", ""]
    return "\n".join(l)


def seccion_amenazas(d):
    seg = d["seguridad"]
    abuso = {m["id"]: m for m in seg["escenarios_abuso"]}
    l = ["_Sección generada desde `vanaheim.yaml` con `python tools/prd.py`: no editar a mano._", "",
         f"**ASVS objetivo: {seg['nivel_asvs']}.** {seg['justificacion']}", "",
         "### Escenarios de abuso", "", "| ID | Quién | Abuso | Impacto | Historia | OWASP |", "|---|---|---|---|---|---|"]
    for m in seg["escenarios_abuso"]:
        l.append(f"| {m['id']} | {m['abusador']} | {m['abuso']} | {m['impacto']} | {m['historia_afectada']} | {m['owasp']} |")
    l += ["", "### Evaluación inicial (DREAD)", "",
          "Probabilidad = (Reproducibilidad + Explotabilidad + Descubribilidad) / 30; impacto = (Daño + Usuarios afectados) / 20.", "",
          "| ID | Activo | Escenario | D | R | E | A | Di | Media | Requisito |", "|---|---|---|---|---|---|---|---|---|---|"]
    puntos = []
    for t in sorted(seg["threat_assessment_inicial"], key=lambda t: -sum(t["dread"].values())):
        x = t["dread"]
        media = sum(x.values()) / 5
        l.append(f"| {t['id']} | {t['activo']} | {t['escenario']} | {x['d']} | {x['r']} | {x['e']} | {x['a']} | {x['di']} | {media:.1f} | {t['requisito']} |")
        puntos.append((t["id"], (x["r"] + x["e"] + x["di"]) / 30, (x["d"] + x["a"]) / 20))
    l += ["", "```mermaid", "quadrantChart", "  title DREAD inicial de Vanaheim", "  x-axis Poco probable --> Muy probable",
          "  y-axis Poco impacto --> Mucho impacto", "  quadrant-1 Mitigar ya", "  quadrant-2 Mitigar en el diseño",
          "  quadrant-3 Aceptar y vigilar", "  quadrant-4 Detectar pronto"]
    for i, x, y in puntos:
        l.append(f"  {i.replace('-', '')}: [{x:.2f}, {y:.2f}]")
    l += ["```", "", "### Requisitos de seguridad", "", "| ID | Requisito | ASVS | Nivel | OWASP |", "|---|---|---|---|---|"]
    for r in seg["requisitos_seguridad"]:
        l.append(f"| {r['id']} | {r['texto']} | {r['asvs']} | {r['nivel']} | {r['owasp']} |")
    if seg.get("excepciones"):
        l += ["", "### Excepciones", ""]
        for e in seg["excepciones"]:
            l.append(f"- **{e['control']}**: {e['motivo']} Aprobada por: {e['aprobada_por'] or '**pendiente (CP-0.3)**'}.")
    l.append("")
    return "\n".join(l)


def reemplaza(texto, nuevo, nombre):
    if INI not in texto or FIN not in texto:
        raise SystemExit(f"{nombre}: faltan las marcas {INI} / {FIN}")
    a, resto = texto.split(INI, 1)
    _, b = resto.split(FIN, 1)
    return f"{a}{INI}\n{nuevo}\n{FIN}{b}"


def main():
    comprobar = "--comprobar" in sys.argv
    d = carga()
    errores = valida(d)
    if errores:
        print("\n".join(errores))
        return 1
    salidas = {YAML: escribe_rtm(rtm(d))}
    por_fichero = {}
    for ep, f in PRD_POR_EPICA.items():
        por_fichero.setdefault(f, []).append(ep)
    for f, eps in por_fichero.items():
        ruta = RAIZ / "docs/01-requirements" / f
        salidas[ruta] = reemplaza(ruta.read_text(encoding="utf-8"), seccion_epica(d, eps), f)
    ruta = RAIZ / "docs/01-requirements/vanaheim.md"
    salidas[ruta] = reemplaza(ruta.read_text(encoding="utf-8"), seccion_amenazas(d), "vanaheim.md")
    cambios = [str(r.relative_to(RAIZ)) for r, t in salidas.items() if r.read_text(encoding="utf-8") != t]
    if comprobar:
        if cambios:
            print("Desactualizados (ejecuta python tools/prd.py):", ", ".join(cambios))
            return 1
        print("PRD y RTM al día")
        return 0
    for r, t in salidas.items():
        r.write_bytes(t.encode("utf-8"))
    n = sum(len(u["criterios"]) for u in d["historias"])
    print(f"ok: {len(d['historias'])} historias, {n} AC; actualizados: {', '.join(cambios) or 'nada'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
