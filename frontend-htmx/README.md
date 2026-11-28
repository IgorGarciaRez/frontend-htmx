# Gestão de TCCs: front-end em HTMX

Front-end do Sistema de Gestão de TCCs, desenvolvido com HTMX e Flask. Consome a API REST em Django REST
Framework disponibilizada para a disciplina, sem alterações no backend.

## Arquitetura

```
Navegador (HTML + HTMX)  ⇄  Flask + Jinja (front-end)  ⇄  API REST em Django (backend)
```

O HTMX trabalha com HTML e a API retorna JSON. O Flask consulta a API (`api.py`), gera o HTML com templates
Jinja e o envia ao navegador.

## Funcionalidades

- Listagem, busca e paginação de TCCs, alunos, professores, cursos, departamentos e unidades acadêmicas
- Filtros de TCCs por status, tipo e semestre
- Cadastro, edição e exclusão de todas as entidades, com aviso de exclusão em cascata
- Alteração de status do TCC na listagem e no detalhe
- Envio, visualização, download, substituição e remoção do PDF do TCC
- Dashboard com indicadores e gráficos
- Mensagens de erro quando a API está indisponível ou recusa os dados

## Requisitos

- Python 3.12 ou superior
- Backend na pasta `projeto-gestao-tccs-main`, no mesmo nível desta pasta

## Execução

```
python iniciar.py            # Linux: python3 iniciar.py
python iniciar.py --resetar  # recarrega os dados de exemplo
```

O script cria os ambientes virtuais, instala as dependências, aplica as migrations, inicia o backend
(porta 8000) e o front-end (porta 5000) e abre o navegador.

Execução manual (Windows; no Linux, use `venv/bin/` no lugar de `venv\Scripts\`):

```
# backend
cd projeto-gestao-tccs-main
python -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\python manage.py migrate
venv\Scripts\python load.py
venv\Scripts\python manage.py runserver

# front-end
cd frontend-htmx
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python app.py
```

O endereço da API é definido pela variável de ambiente `API_URL` (padrão: `http://127.0.0.1:8000/api`).

## Testes

Com o backend em execução:

```
.venv\Scripts\python testes.py
```

## Estrutura

```
app.py        rotas, validações e tratamento de erros
api.py        cliente da API REST
templates/    páginas e fragmentos HTMX (prefixo _)
static/       HTMX, Chart.js, Pico.css, app.css e app.js
exemplos/     arquivos para teste do envio de PDF
testes.py     testes automatizados
iniciar.py    preparação e inicialização do sistema
```
