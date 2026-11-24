"""Cliente da API REST. Converte falhas de comunicação e erros HTTP em ApiError."""
import os
import time
from urllib.parse import urljoin, urlparse

import requests

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000/api").rstrip("/")
TIMEOUT = (3, 15)  # segundos: (conexão, resposta)

_sessao = requests.Session()
_sessao.trust_env = False  # Ignora o proxy do sistema; a API é local.
_sessao.headers["Accept"] = "application/json"


class ApiError(Exception):
    def __init__(self, mensagem, status=None, campos=None):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status  # Código HTTP; None quando não há resposta.
        self.campos = campos or {}  # Erros por campo (resposta 400).


def _requisitar(metodo, url, **kwargs):
    try:
        return _sessao.request(metodo, url, timeout=TIMEOUT, **kwargs)
    except requests.ConnectionError:
        raise ApiError(f"Não foi possível conectar à API ({API_URL}). Verifique se o backend está em execução.") from None
    except requests.Timeout:
        raise ApiError("A API demorou demais para responder. Tente novamente.") from None
    except requests.RequestException:
        raise ApiError("Falha de comunicação com a API.") from None


def chamar(metodo, caminho, **kwargs):
    """Executa a requisição e retorna o JSON. Erros geram ApiError."""
    r = _requisitar(metodo, f"{API_URL}/{caminho.strip('/')}/", **kwargs)
    if r.status_code == 204:
        return None
    if r.ok:
        try:
            return r.json()
        except ValueError:
            raise ApiError("A API devolveu uma resposta inválida.", r.status_code) from None
    if r.status_code == 400:
        raise ApiError("A API recusou os dados enviados.", 400, _erros_por_campo(r))
    if r.status_code == 404:
        raise ApiError("Registro não encontrado. Ele pode ter sido excluído.", 404)
    if r.status_code >= 500:
        # A página de erro HTML do Django não é repassada.
        raise ApiError("A API teve um erro interno. Tente novamente em instantes.", r.status_code)
    raise ApiError(f"A API recusou a operação (código {r.status_code}).", r.status_code)


def _erros_por_campo(r):
    """Converte os erros do DRF em uma mensagem por campo."""
    try:
        corpo = r.json()
    except ValueError:
        return {"geral": "Dados inválidos."}
    if not isinstance(corpo, dict):
        corpo = {"geral": corpo}
    return {campo: _texto(msg) for campo, msg in corpo.items()}


def _texto(msg):
    if isinstance(msg, list):
        return " ".join(_texto(m) for m in msg)
    if isinstance(msg, dict):
        return " ".join(_texto(m) for m in msg.values())
    s = str(msg)
    return s[:1].upper() + s[1:]


def baixar(url_arquivo):
    """Baixa um arquivo de mídia do host da API."""
    origem = urlparse(API_URL)
    url = urljoin(f"{origem.scheme}://{origem.netloc}", urlparse(url_arquivo).path)
    r = _requisitar("GET", url)
    if r.status_code == 404:
        raise ApiError("O arquivo PDF não foi encontrado no servidor.", 404)
    if not r.ok:
        raise ApiError("Não foi possível baixar o PDF agora. Tente novamente.", r.status_code)
    return r.content


def verificar():
    """Verifica se a API responde e mede o tempo de resposta."""
    inicio = time.perf_counter()
    try:
        r = _sessao.get(f"{API_URL}/", timeout=3)
        online, erro = r.ok, ("" if r.ok else f"A API respondeu com código {r.status_code}.")
    except requests.RequestException:
        online, erro = False, f"Sem resposta de {API_URL}."
    return {"online": online, "ms": round((time.perf_counter() - inicio) * 1000), "erro": erro, "url": API_URL}
