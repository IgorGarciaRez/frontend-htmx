"""Front-end do Sistema de Gestão de TCCs: rotas Flask que consomem a API REST e retornam HTML."""
import io
import json
import math
import os
import unicodedata
from datetime import datetime
from urllib.parse import unquote, urlencode, urlparse

from flask import Flask, abort, flash, make_response, render_template, request, send_file
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

import api
from api import ApiError

app = Flask(__name__)
app.secret_key = os.urandom(16)
MAX_PDF_MB = 10
app.config["MAX_CONTENT_LENGTH"] = (MAX_PDF_MB + 1) * 1024 * 1024

# Valores de core/models.py do backend.
STATUS = {"0": "Em Elaboração", "1": "Enviado", "2": "Aprovado", "3": "Reprovado"}
TIPOS = {"MONOGRAFIA": "Monografia", "RELATORIO_ESTAGIO": "Relatório de Estágio",
         "RELATORIO_TECNICO": "Relatório Técnico", "ARTIGO": "Artigo"}
IDIOMAS = {"PT": "Português", "EN": "Inglês"}
SEMESTRES = [f"{ano}/{s}" for ano in range(2020, 2027) for s in (1, 2)][:-1]  # 2020/1 a 2026/1


def campo(nome, rotulo, max=255, fk=None):
    return {"nome": nome, "rotulo": rotulo, "max": max, "fk": fk}


def _com_sigla(r):
    return f"{r['nome']} ({r['sigla']})"


ENTIDADES = {
    "unidades": {"api": "unidades-academicas", "titulo": "Unidades Acadêmicas", "singular": "Unidade acadêmica",
                 "g": "a", "rotulo": _com_sigla,
                 "campos": [campo("nome", "Nome"), campo("sigla", "Sigla", 10)]},
    "departamentos": {"api": "departamentos", "titulo": "Departamentos", "singular": "Departamento",
                      "g": "o", "rotulo": _com_sigla,
                      "campos": [campo("nome", "Nome"), campo("sigla", "Sigla", 10),
                                 campo("unidade_academica", "Unidade acadêmica", fk="unidades")]},
    "cursos": {"api": "cursos", "titulo": "Cursos", "singular": "Curso", "g": "o", "rotulo": _com_sigla,
               "campos": [campo("nome", "Nome"), campo("sigla", "Sigla", 10), campo("codigo", "Código", 50)]},
    "alunos": {"api": "alunos", "titulo": "Alunos", "singular": "Aluno", "g": "o",
               "rotulo": lambda r: f"{r['nome']} ({r['matricula']})",
               "campos": [campo("nome", "Nome"), campo("matricula", "Matrícula", 50), campo("curso", "Curso", fk="cursos")]},
    "professores": {"api": "professores", "titulo": "Professores", "singular": "Professor", "g": "o",
                    "rotulo": lambda r: r["nome"],
                    "campos": [campo("nome", "Nome"), campo("departamento", "Departamento", fk="departamentos")]},
    "tccs": {"api": "tccs", "titulo": "TCCs", "singular": "TCC", "g": "o", "rotulo": lambda r: r["titulo"]},
}

MENU = [("/", "Dashboard"), ("/tccs", "TCCs"), ("/alunos", "Alunos"), ("/professores", "Professores"),
        ("/cursos", "Cursos"), ("/departamentos", "Departamentos"), ("/unidades", "Unidades")]

app.jinja_env.globals.update(STATUS=STATUS, TIPOS=TIPOS, IDIOMAS=IDIOMAS, MENU=MENU, MAX_PDF_MB=MAX_PDF_MB,
                             SEMESTRES=[(s, s) for s in SEMESTRES])


@app.template_global()
def ativo(href):
    return request.path == "/" if href == "/" else request.path.startswith(href)


@app.template_global()
def url_pagina(p):
    args = {k: v for k, v in request.args.items() if v and k != "pagina"}
    return f"{request.path}?{urlencode({**args, 'pagina': p})}"


# Utilidades

def normalizar(texto):
    """Remove acentos e converte para minúsculas."""
    return unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode().casefold()


def casa(busca, *textos):
    alvo = normalizar(" ".join(str(t) for t in textos if t))
    return all(termo in alvo for termo in normalizar(busca).split())


def paginar(itens, pagina, por_pagina=10):
    total = max(1, math.ceil(len(itens) / por_pagina))
    pagina = min(max(1, pagina), total)
    return itens[(pagina - 1) * por_pagina: pagina * por_pagina], pagina, total


def plural(n, singular, plural_=None):
    return f"{n} {singular if n == 1 else (plural_ or singular + 's')}"


def listar(chave):
    return api.chamar("GET", ENTIDADES[chave]["api"])


def mapa(chave):
    return {r["id"]: r for r in listar(chave)}


def opcoes(chave):
    rotulo = ENTIDADES[chave]["rotulo"]
    return sorted(((r["id"], rotulo(r)) for r in listar(chave)), key=lambda o: normalizar(o[1]))


def cfg_ou_404(chave):
    if chave not in ENTIDADES or chave == "tccs":  # TCCs têm rotas próprias
        abort(404)
    return ENTIDADES[chave]


def codigo_http(e):
    return {None: 503, 400: 422, 404: 404}.get(e.status, 502)


# Respostas HTMX

def eh_fragmento():
    """Indica se a requisição HTMX espera apenas um fragmento de página."""
    h = request.headers
    return h.get("HX-Request") == "true" and h.get("HX-Boosted") != "true" and not h.get("HX-History-Restore-Request")


def amigavel(resp):
    """Marca a resposta de erro para que o HTMX exiba o conteúdo (ver app.js)."""
    resp.headers["X-Amigavel"] = "1"
    return resp


def gatilho_toast(resp, msg, tipo):
    resp.headers["HX-Trigger"] = json.dumps({"toast": {"tipo": tipo, "msg": msg}})
    return amigavel(resp)


def toast(msg, tipo="erro", status=200):
    """Resposta vazia com aviso. A tela não é alterada."""
    resp = make_response("", status)
    resp.headers["HX-Reswap"] = "none"
    return gatilho_toast(resp, msg, tipo)


def ir_para(url, msg):
    flash(msg, "sucesso")
    resp = make_response("", 200)
    resp.headers["HX-Location"] = json.dumps({"path": url, "target": "body", "swap": "innerHTML show:window:top"})
    return resp


def erros_form(campos, erros):
    """Retorna os erros de validação de cada campo (out-of-band swap)."""
    geral = " ".join(v for k, v in erros.items() if k not in campos) or "Corrija os campos destacados."
    html = render_template("_erros.html", campos=campos, erros=erros, geral=geral)
    return amigavel(make_response(html, 422))


def pagina_erro(titulo, mensagem, status, tentar=False):
    html = render_template("erro.html", titulo=titulo, mensagem=mensagem, tentar=tentar,
                           agora=datetime.now().strftime("%H:%M:%S"))
    return amigavel(make_response(html, status))


# Tratadores de erro

@app.errorhandler(ApiError)
def erro_api(e):
    if eh_fragmento():
        return toast(e.mensagem, status=codigo_http(e))
    titulo = "Registro não encontrado" if e.status == 404 else "Não foi possível carregar esta página"
    return pagina_erro(titulo, e.mensagem, codigo_http(e), tentar=e.status != 404)


MENSAGENS_HTTP = {
    404: ("Página não encontrada", "O endereço acessado não existe."),
    405: ("Operação não permitida", "Esta ação não está disponível neste endereço."),
    413: ("Arquivo grande demais", f"O limite de envio é {MAX_PDF_MB} MB."),
}


@app.errorhandler(HTTPException)
def erro_http(e):
    titulo, msg = MENSAGENS_HTTP.get(e.code, ("Algo deu errado", "A requisição não pôde ser concluída."))
    if eh_fragmento():
        return toast(msg, status=e.code)
    return pagina_erro(titulo, msg, e.code)


@app.errorhandler(Exception)
def erro_inesperado(e):
    app.logger.exception("Erro inesperado em %s %s", request.method, request.path)
    msg = "Ocorreu um erro inesperado. Tente novamente."
    if eh_fragmento():
        return toast(msg, status=500)
    return pagina_erro("Algo deu errado", msg, 500, tentar=True)


# Dashboard e status

def grafico(titulo, itens, links=None, ordenar=True):
    if ordenar:
        itens = sorted(itens, key=lambda kv: (-kv[1], normalizar(kv[0])))
    return {"titulo": titulo, "labels": [k for k, _ in itens], "valores": [v for _, v in itens], "links": links}


@app.get("/")
def dashboard():
    est = api.chamar("GET", "tccs/estatisticas")
    tipo_cod = {v: k for k, v in TIPOS.items()}
    por_tipo = est.get("por_tipo", {})
    semestres = sorted(est.get("por_semestre", {}).items())
    graficos = [
        grafico("TCCs por semestre de defesa", semestres, ordenar=False,
                links=[f"/tccs?{urlencode({'semestre': s})}" for s, _ in semestres]),
        grafico("TCCs por tipo", por_tipo.items()),
        grafico("TCCs por curso", est.get("por_curso", {}).items()),
        grafico("Orientadores com mais TCCs (top 10)", sorted(est.get("por_orientador", {}).items(),
                                                             key=lambda kv: -kv[1])[:10]),
        grafico("TCCs por departamento do orientador", est.get("por_departamento", {}).items()),
        grafico("TCCs por unidade acadêmica", est.get("por_unidade_academica", {}).items()),
    ]
    graficos[1]["links"] = [f"/tccs?tipo={tipo_cod.get(t, '')}" for t in graficos[1]["labels"]]
    return render_template("dashboard.html", est=est, graficos=graficos)


@app.get("/status")
def status():
    v = api.verificar()
    contagens = {}
    if v["online"]:
        for chave, cfg in ENTIDADES.items():
            try:
                contagens[cfg["titulo"]] = len(listar(chave))
            except ApiError as e:
                contagens[cfg["titulo"]] = e.mensagem
    return render_template("status.html", v=v, contagens=contagens)


@app.get("/status/indicador")
def indicador():
    return render_template("_indicador.html", v=api.verificar())


# TCCs

PAPEIS = {"orientador": "Orientador", "coorientador": "Coorientador", "presidente": "Presidente da banca",
          "primeiro_membro": "1º membro", "segundo_membro": "2º membro"}
OBRIGATORIOS_TCC = ["titulo", "resumo", "palavras_chave", "tipo", "idioma", "aluno",
                    "orientador", "presidente", "primeiro_membro", "segundo_membro"]
CAMPOS_TCC = OBRIGATORIOS_TCC + ["coorientador", "semestre_letivo_defesa", "status", "arquivo"]


def enriquecer(t, alunos, profs, cursos):
    """Substitui os IDs retornados pela API pelos nomes."""
    aluno = alunos.get(t["aluno"], {})
    extra = {f"{p}_nome": profs.get(t.get(p), {}).get("nome", "—") for p in PAPEIS}
    return {**t, **extra, "aluno_nome": aluno.get("nome", "—"), "matricula": aluno.get("matricula", ""),
            "curso_nome": cursos.get(aluno.get("curso"), {}).get("nome", "—"),
            "palavras": [p.strip() for p in (t.get("palavras_chave") or "").split(",") if p.strip()]}


@app.get("/tccs")
def tccs():
    f = {k: request.args.get(k, "").strip() for k in ("q", "status", "tipo", "semestre")}
    alunos, profs, cursos = mapa("alunos"), mapa("professores"), mapa("cursos")
    linhas = []
    for t in api.chamar("GET", "tccs"):
        t = enriquecer(t, alunos, profs, cursos)
        if f["status"] and t["status"] != f["status"]:
            continue
        if f["tipo"] and t["tipo"] != f["tipo"]:
            continue
        if f["semestre"] and t["semestre_letivo_defesa"] != f["semestre"]:
            continue
        if f["q"] and not casa(f["q"], t["titulo"], t["resumo"], t["palavras_chave"], t["aluno_nome"],
                               t["matricula"], t["orientador_nome"], t["curso_nome"]):
            continue
        linhas.append(t)
    linhas.sort(key=lambda t: normalizar(t["titulo"]))
    total_itens = len(linhas)
    linhas, pagina, total_paginas = paginar(linhas, request.args.get("pagina", 1, type=int))
    return render_template("tccs_lista.html", linhas=linhas, f=f, pagina=pagina, total_paginas=total_paginas,
                           total_itens=total_itens, filtrando=any(f.values()))


@app.get("/tccs/<int:id_>")
def detalhe_tcc(id_):
    t = api.chamar("GET", f"tccs/{id_}")
    return render_template("tcc_detalhe.html", t=enriquecer(t, mapa("alunos"), mapa("professores"), mapa("cursos")))


def validar_tcc(d):
    erros = {c: "Campo obrigatório." for c in OBRIGATORIOS_TCC if not d.get(c)}
    vistos = {}
    for c in ("presidente", "primeiro_membro", "segundo_membro"):
        prof = d.get(c)
        if prof and prof in vistos:
            erros.setdefault(c, f"Este professor já está na banca como {PAPEIS[vistos[prof]].lower()}.")
        vistos.setdefault(prof, c)
    if d.get("coorientador") and d["coorientador"] == d.get("orientador"):
        erros["coorientador"] = "O coorientador precisa ser diferente do orientador."
    return erros


def validar_pdf(arq):
    """Retorna a mensagem de erro ou None. O PDF é opcional."""
    if not arq or not arq.filename:
        return None
    if not arq.filename.lower().endswith(".pdf"):
        return "O arquivo precisa ser um .pdf."
    arq.stream.seek(0, os.SEEK_END)
    tamanho = arq.stream.tell()
    arq.stream.seek(0)
    if tamanho > MAX_PDF_MB * 1024 * 1024:
        return f"O PDF tem {tamanho / 1048576:.1f} MB; o limite é {MAX_PDF_MB} MB."
    assinatura = arq.stream.read(5)
    arq.stream.seek(0)
    if assinatura != b"%PDF-":
        return "Este arquivo não é um PDF válido (o conteúdo não é de PDF, mesmo com a extensão .pdf)."
    return None


def arquivo_para_api(arq):
    if not arq or not arq.filename:
        return None
    nome = secure_filename(arq.filename) or "tcc.pdf"
    return {"arquivo": (nome if nome.lower().endswith(".pdf") else nome + ".pdf", arq.stream, "application/pdf")}


@app.route("/tccs/novo", methods=["GET", "POST"])
@app.route("/tccs/<int:id_>/editar", methods=["GET", "POST"])
def form_tcc(id_=None):
    if request.method == "GET":
        tcc = api.chamar("GET", f"tccs/{id_}") if id_ else {"status": "0"}
        return render_template("tcc_form.html", tcc=tcc, id_=id_, alunos=opcoes("alunos"),
                               professores=opcoes("professores"))

    campos = [c for c in CAMPOS_TCC if not (id_ and c == "status")]  # Na edição, o status tem rota própria.
    dados = {c: request.form.get(c, "").strip() for c in campos if c != "arquivo"}
    if not id_:
        dados["status"] = dados["status"] or "0"
    erros = validar_tcc(dados)
    arquivo = request.files.get("arquivo")
    if erro_pdf := validar_pdf(arquivo):
        erros["arquivo"] = erro_pdf
    if erros:
        return erros_form(campos, erros)
    try:
        if id_:
            tcc = api.chamar("PATCH", f"tccs/{id_}", data=dados, files=arquivo_para_api(arquivo))
        else:
            tcc = api.chamar("POST", "tccs", data=dados, files=arquivo_para_api(arquivo))
    except ApiError as e:
        if not e.campos:
            raise
        return erros_form(campos, e.campos)
    return ir_para(f"/tccs/{tcc['id']}", "TCC atualizado com sucesso." if id_ else "TCC cadastrado com sucesso.")


def resposta_status(id_, status_, msg, codigo, tipo):
    resp = make_response(render_template("_status.html", id_=id_, status=status_), codigo)
    return gatilho_toast(resp, msg, tipo)


@app.patch("/tccs/<int:id_>/status")
def mudar_status(id_):
    novo, anterior = request.form.get("status", ""), request.form.get("anterior", "")
    if novo not in STATUS:
        return resposta_status(id_, anterior, "Status inválido.", 422, "erro")
    try:
        api.chamar("PATCH", f"tccs/{id_}", data={"status": novo})
    except ApiError as e:
        # Retorna o select com o valor anterior.
        return resposta_status(id_, anterior, f"Status não alterado. {e.mensagem}", codigo_http(e), "erro")
    return resposta_status(id_, novo, f"Status alterado para “{STATUS[novo]}”.", 200, "sucesso")


@app.get("/tccs/<int:id_>/pdf")
def ver_pdf(id_):
    tcc = api.chamar("GET", f"tccs/{id_}")
    if not tcc.get("arquivo"):
        raise ApiError("Este TCC ainda não tem PDF enviado.", 404)
    conteudo = api.baixar(tcc["arquivo"])
    nome = unquote(urlparse(tcc["arquivo"]).path.rsplit("/", 1)[-1]) or f"tcc-{id_}.pdf"
    return send_file(io.BytesIO(conteudo), mimetype="application/pdf",
                     as_attachment=bool(request.args.get("baixar")), download_name=nome)


@app.post("/tccs/<int:id_>/pdf")
def enviar_pdf(id_):
    arq = request.files.get("arquivo")
    erro = validar_pdf(arq) if arq and arq.filename else "Selecione um arquivo PDF."
    if erro:
        return erros_form(["arquivo"], {"arquivo": erro})
    try:
        api.chamar("PATCH", f"tccs/{id_}", files=arquivo_para_api(arq))
    except ApiError as e:
        if not e.campos:
            raise
        return erros_form(["arquivo"], e.campos)
    return ir_para(f"/tccs/{id_}", "PDF enviado com sucesso.")


@app.delete("/tccs/<int:id_>/pdf")
def remover_pdf(id_):
    api.chamar("PATCH", f"tccs/{id_}", data={"arquivo": ""})
    return ir_para(f"/tccs/{id_}", "PDF removido.")


# Exclusão

PAPEIS_CASCATA = ("orientador", "presidente", "primeiro_membro", "segundo_membro")  # on_delete=CASCADE no backend


def impacto_exclusao(chave, id_):
    """Lista os registros que serão excluídos em cascata."""
    if chave == "tccs":
        return []
    deps = ({d["id"] for d in listar("departamentos") if d["unidade_academica"] == id_} if chave == "unidades"
            else {id_} if chave == "departamentos" else set())
    profs = ({p["id"] for p in listar("professores") if p["departamento"] in deps} if deps
             else {id_} if chave == "professores" else set())
    alunos = ({a["id"] for a in listar("alunos") if a["curso"] == id_} if chave == "cursos"
              else {id_} if chave == "alunos" else set())
    tccs_ = [t for t in api.chamar("GET", "tccs")
             if t["aluno"] in alunos or any(t[p] in profs for p in PAPEIS_CASCATA)]
    itens = []
    if chave == "unidades":
        itens.append(plural(len(deps), "departamento"))
    if chave in ("unidades", "departamentos"):
        itens.append(plural(len(profs), "professor", "professores"))
    if chave == "cursos":
        itens.append(plural(len(alunos), "aluno"))
    itens.append(plural(len(tccs_), "TCC"))
    return [i for i in itens if not i.startswith("0 ")]


@app.get("/<chave>/<int:id_>/excluir")
def confirmar_exclusao(chave, id_):
    cfg = ENTIDADES.get(chave) or abort(404)
    registro = api.chamar("GET", f"{cfg['api']}/{id_}")
    return render_template("_confirmar_exclusao.html", cfg=cfg, chave=chave, id_=id_,
                           nome=cfg["rotulo"](registro), impacto=impacto_exclusao(chave, id_))


@app.delete("/<chave>/<int:id_>")
def excluir(chave, id_):
    cfg = ENTIDADES.get(chave) or abort(404)
    api.chamar("DELETE", f"{cfg['api']}/{id_}")
    atual = urlparse(request.headers.get("HX-Current-URL", ""))
    if atual.path and not atual.path.startswith(f"/{chave}/{id_}"):
        destino = atual.path + (f"?{atual.query}" if atual.query else "")  # Mantém a lista e os filtros atuais.
    else:
        destino = f"/{chave}"
    return ir_para(destino, f"{cfg['singular']} excluíd{cfg['g']} com sucesso.")


# Cadastros: unidades, departamentos, cursos, alunos e professores

def valor_exibido(c, r, fks):
    v = r.get(c["nome"])
    if c["fk"]:
        alvo = fks[c["fk"]].get(v)
        return ENTIDADES[c["fk"]]["rotulo"](alvo) if alvo else "—"
    return v if v not in (None, "") else "—"


@app.get("/<chave>")
def lista(chave):
    cfg = cfg_ou_404(chave)
    q = request.args.get("q", "").strip()
    fks = {c["fk"]: mapa(c["fk"]) for c in cfg["campos"] if c["fk"]}
    linhas = []
    for r in listar(chave):
        valores = [valor_exibido(c, r, fks) for c in cfg["campos"]]
        if not q or casa(q, *valores):
            linhas.append({"id": r["id"], "valores": valores})
    linhas.sort(key=lambda l: normalizar(l["valores"][0]))
    total_itens = len(linhas)
    linhas, pagina, total_paginas = paginar(linhas, request.args.get("pagina", 1, type=int))
    return render_template("lista.html", cfg=cfg, chave=chave, linhas=linhas, q=q, pagina=pagina,
                           total_paginas=total_paginas, total_itens=total_itens)


@app.route("/<chave>/novo", methods=["GET", "POST"])
@app.route("/<chave>/<int:id_>/editar", methods=["GET", "POST"])
def form_entidade(chave, id_=None):
    cfg = cfg_ou_404(chave)
    nomes = [c["nome"] for c in cfg["campos"]]
    if request.method == "GET":
        registro = api.chamar("GET", f"{cfg['api']}/{id_}") if id_ else {}
        fks = {c["fk"]: opcoes(c["fk"]) for c in cfg["campos"] if c["fk"]}
        return render_template("form.html", cfg=cfg, chave=chave, registro=registro, opcoes=fks, id_=id_)

    dados = {n: request.form.get(n, "").strip() for n in nomes}
    erros = {n: "Campo obrigatório." for n, v in dados.items() if not v}
    if erros:
        return erros_form(nomes, erros)
    try:
        if id_:
            api.chamar("PATCH", f"{cfg['api']}/{id_}", data=dados)
        else:
            api.chamar("POST", cfg["api"], data=dados)
    except ApiError as e:
        if not e.campos:
            raise
        return erros_form(nomes, e.campos)
    acao = "atualizad" if id_ else "cadastrad"
    return ir_para(f"/{chave}", f"{cfg['singular']} {acao}{cfg['g']} com sucesso.")


if __name__ == "__main__":
    # debug desativado para não exibir traceback.
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
