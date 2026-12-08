# ⛅ Clima Agora — Streamlit + OpenWeather

Aplicação web em Python/Streamlit que consulta a API OpenWeather e mostra:

- **Clima atual** da cidade buscada: temperatura, sensação térmica, mín/máx, umidade, vento, pressão, nuvens, visibilidade, nascer/pôr do sol e **ícone** da condição.
- **Previsão para os próximos dias** (endpoint `/data/2.5/forecast`, 5 dias em intervalos de 3 h), com resumo diário.
- **Gráficos (Plotly)**: variação de temperatura a cada 3 h, mín/máx por dia e probabilidade de chuva.
- **Tratamento de erros**: cidade não encontrada (404), falha de conexão/timeout, API Key inválida (401), limite de requisições (429) e respostas JSON inválidas ou incompletas.

## Como executar

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
```

Configure a chave (crie uma gratuita em https://home.openweathermap.org/api_keys) de **uma** das formas:

1. **Streamlit Secrets** — copie `.streamlit/secrets.toml.example` para `.streamlit/secrets.toml` e preencha `OPENWEATHER_API_KEY`.
2. **Variável de ambiente** — `OPENWEATHER_API_KEY=...` (ou arquivo `.env`, baseado em `.env.example`).

```bash
streamlit run app.py
```

## Organização do código (`app.py`)

| Função | Papel |
|---|---|
| `obter_api_key` | Lê a chave de `st.secrets` ou da variável de ambiente |
| `requisitar_api` | Requisição HTTP, validação do status e do JSON |
| `buscar_clima_atual` / `buscar_previsao` | Chamadas aos endpoints `weather` e `forecast` (com cache de 10 min) |
| `extrair_clima_atual` / `montar_dataframe_previsao` / `resumir_por_dia` | Tratamento do JSON |
| `grafico_*` | Gráficos Plotly |
| `exibir_*` / `main` | Interface Streamlit |
