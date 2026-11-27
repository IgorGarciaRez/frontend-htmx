"""Testes do front-end. Uso, com o backend em execução: python testes.py"""
import io
import json
from pathlib import Path

import api
from app import app

cliente = app.test_client()
HX = {"HX-Request": "true"}
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
NOME_PDF = "teste-automatizado.pdf"


def texto(r):
    return r.get_data(as_text=True)


def destino(r):
    return json.loads(r.headers.get("HX-Location", "{}")).get("path", "")


# API indisponível
url_api = api.API_URL
api.API_URL = "http://127.0.0.1:9/api"
r = cliente.get("/tccs")
assert r.status_code == 503 and "Não foi possível conectar" in texto(r)
r = cliente.post("/cursos/novo", data={"nome": "X", "sigla": "X", "codigo": "X"}, headers=HX)
assert r.status_code == 503 and r.headers.get("HX-Reswap") == "none"
api.API_URL = url_api

assert api.verificar()["online"], f"O backend não responde em {api.API_URL}."

# Páginas
for pagina in ["/", "/tccs", "/alunos", "/professores", "/cursos", "/departamentos", "/unidades", "/status", "/tccs/novo"]:
    assert cliente.get(pagina).status_code == 200, pagina

# Cadastro de TCC
alunos, profs = api.chamar("GET", "alunos"), api.chamar("GET", "professores")
tcc = {"titulo": "TCC de teste", "resumo": "Resumo.", "palavras_chave": "teste", "tipo": "ARTIGO", "idioma": "PT",
       "aluno": alunos[0]["id"], "orientador": profs[0]["id"], "coorientador": "", "presidente": profs[0]["id"],
       "primeiro_membro": profs[1]["id"], "segundo_membro": profs[2]["id"], "semestre_letivo_defesa": "2025/2",
       "status": "0"}
r = cliente.post("/tccs/novo", data={**tcc, "segundo_membro": profs[0]["id"]}, headers=HX)
assert r.status_code == 422 and "já está na banca" in texto(r)
r = cliente.post("/tccs/novo", data={**tcc, "arquivo": (io.BytesIO(b"texto"), "falso.pdf")}, headers=HX)
assert r.status_code == 422 and "não é um PDF válido" in texto(r)
r = cliente.post("/tccs/novo", data={**tcc, "arquivo": (io.BytesIO(PDF), NOME_PDF)}, headers=HX)
assert r.status_code == 200 and destino(r).startswith("/tccs/")
id_ = destino(r).rsplit("/", 1)[1]

# PDF, status e exclusão
try:
    assert cliente.get(f"/tccs/{id_}/pdf").data.startswith(b"%PDF-")
    r = cliente.patch(f"/tccs/{id_}/status", data={"status": "2", "anterior": "0"}, headers=HX)
    assert r.status_code == 200 and api.chamar("GET", f"tccs/{id_}")["status"] == "2"
finally:
    r = cliente.delete(f"/tccs/{id_}", headers=HX)
    for arq in (Path(__file__).resolve().parent.parent / "projeto-gestao-tccs-main/media/tccs").glob("teste-automatizado*.pdf"):
        arq.unlink()  # O Django não remove o arquivo ao excluir o TCC.
assert r.status_code == 200 and cliente.get(f"/tccs/{id_}").status_code == 404

print("Testes concluídos sem falhas.")
