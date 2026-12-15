"""Client MCP minimal : lance le serveur en stdio, comme le ferait Claude Desktop, et appelle ses outils.

    python -m mcp_server.demo_client                       # amoxicilline, retriever BM25 (démarrage rapide)
    python -m mcp_server.demo_client --drug ibuprofène --retriever hybride
    python -m mcp_server.demo_client --url http://localhost:8001/mcp     # serveur HTTP déjà lancé (Docker)
    python -m mcp_server.demo_client --interaction ibuprofène warfarine   # appelle aussi check_interaction

Sert à vérifier le serveur depuis un client extérieur au projet (aucun import du code des outils : tout
passe par le protocole MCP) et de secours pour la démo si Claude Desktop ou MCP Inspector ne sont pas
disponibles.
"""
import argparse
import asyncio
import contextlib
import os
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client

RACINE = Path(__file__).resolve().parents[1]


@contextlib.asynccontextmanager
async def connexion(retriever: str, url: str | None):
    """(lecture, écriture) vers le serveur : HTTP s'il y a une URL, sinon serveur lancé en stdio."""
    if url:
        async with streamablehttp_client(url) as (lecture, ecriture, _):
            yield lecture, ecriture
        return
    serveur = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"], cwd=str(RACINE),
                                    env={**os.environ, "PHARMAVIGIL_RETRIEVER": retriever, "PYTHONIOENCODING": "utf-8"})
    async with stdio_client(serveur) as (lecture, ecriture):
        yield lecture, ecriture


async def demo(drug: str, retriever: str, url: str | None = None, interaction: list[str] | None = None) -> None:
    debut = time.perf_counter()
    async with connexion(retriever, url) as (lecture, ecriture), ClientSession(lecture, ecriture) as session:
        infos = await session.initialize()
        print(f"serveur : {infos.serverInfo.name} (connexion en {time.perf_counter() - debut:.1f} s)")
        for outil in (await session.list_tools()).tools:
            print(f"outil   : {outil.name}({', '.join(outil.inputSchema.get('properties', {}))})")

        debut = time.perf_counter()
        reponse = await session.call_tool("extract_side_effects", {"drug": drug, "tri": "gravite"})
        effets = reponse.structuredContent or {}
        print(f"\nextract_side_effects({drug!r}) : {effets.get('nb_effets', 0)} effets, lus dans "
              f"{effets.get('drug_name') or '—'} ({time.perf_counter() - debut:.1f} s)")
        if effets.get("message"):
            print(f"  {effets['message']}")
        for e in effets.get("effets", [])[:8]:
            print(f"  {e['gravite']:10} {e['frequence']:22} {e['effet']}")

        debut = time.perf_counter()
        reponse = await session.call_tool("search_leaflets", {"query": "effets indésirables", "drug": drug,
                                                             "section": "effets_indesirables", "k": 3})
        recherche = reponse.structuredContent or {}
        print(f"\nsearch_leaflets : {recherche.get('nb_resultats', 0)} passages ({time.perf_counter() - debut:.1f} s)")
        for p in recherche.get("passages", []):
            print(f"  [{p['rang']}] {p['reference']}")

        if interaction:
            a, b = interaction
            debut = time.perf_counter()
            reponse = await session.call_tool("check_interaction", {"drug_a": a, "drug_b": b})
            if reponse.isError:
                texte = " ".join(c.text for c in reponse.content if getattr(c, "text", None))
                print(f"\ncheck_interaction({a!r}, {b!r}) : erreur : {texte}")
                return
            r = reponse.structuredContent or {}
            print(f"\ncheck_interaction({a!r}, {b!r}) : {r.get('niveau')} [{r.get('source')}] "
                  f"({time.perf_counter() - debut:.1f} s)")
            for champ in ("conduite_a_tenir", "mecanisme", "message"):
                if r.get(champ):
                    print(f"  {champ} : {r[champ]}")
            for e in r.get("entrees_thesaurus", [])[:3]:
                print(f"  thésaurus : {e['sujet']} + {e['partenaire']} · {' / '.join(e['niveaux'])} · p. {e['page']}")
            for i, p in enumerate(r.get("passages", [])[:4], 1):
                print(f"  [{i}] {p['drug_name']} · {p['section']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Appeler le serveur MCP PharmaVigil depuis un client extérieur")
    parser.add_argument("--drug", default="amoxicilline")
    parser.add_argument("--retriever", default="bm25", choices=["bm25", "dense", "hybride", "hybride+reranker"],
                        help="retriever du serveur lancé en stdio (sans effet avec --url)")
    parser.add_argument("--url", help="serveur HTTP déjà lancé, ex. http://localhost:8001/mcp")
    parser.add_argument("--interaction", nargs=2, metavar=("DRUG_A", "DRUG_B"),
                        help="appelle aussi check_interaction sur cette paire")
    args = parser.parse_args()
    asyncio.run(demo(args.drug, args.retriever, args.url, args.interaction))


if __name__ == "__main__":
    main()
