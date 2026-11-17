"""Client MCP minimal : lance le serveur en stdio, comme le ferait Claude Desktop, et appelle ses outils.

    python -m mcp_server.demo_client                       # amoxicilline, retriever BM25 (démarrage rapide)
    python -m mcp_server.demo_client --drug ibuprofène --retriever hybride

Sert à vérifier le serveur depuis un client extérieur au projet (aucun import du code des outils : tout
passe par le protocole MCP) et de secours pour la démo si Claude Desktop ou MCP Inspector ne sont pas
disponibles.
"""
import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

RACINE = Path(__file__).resolve().parents[1]


async def demo(drug: str, retriever: str) -> None:
    serveur = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"], cwd=str(RACINE),
                                    env={**os.environ, "PHARMAVIGIL_RETRIEVER": retriever, "PYTHONIOENCODING": "utf-8"})
    debut = time.perf_counter()
    async with stdio_client(serveur) as (lecture, ecriture), ClientSession(lecture, ecriture) as session:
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Appeler le serveur MCP PharmaVigil depuis un client stdio")
    parser.add_argument("--drug", default="amoxicilline")
    parser.add_argument("--retriever", default="bm25", choices=["bm25", "dense", "hybride", "hybride+reranker"])
    args = parser.parse_args()
    asyncio.run(demo(args.drug, args.retriever))


if __name__ == "__main__":
    main()
