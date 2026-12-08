"""
Aplicação de clima com Streamlit + API OpenWeather.

Funcionalidades:
- Busca de clima atual por cidade (temperatura, sensação térmica, umidade, vento, etc.)
- Ícones correspondentes às condições meteorológicas
- Previsão para os próximos dias (endpoint /forecast, 5 dias em intervalos de 3h)
- Gráficos de variação de temperatura (Plotly)
- Tratamento de erros: cidade não encontrada, falha de conexão, resposta inválida

A chave da API é lida de st.secrets["OPENWEATHER_API_KEY"] ou da variável de
ambiente OPENWEATHER_API_KEY — nunca fica escrita no código.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

# --------------------------------------------------------------------------- #
# Configuração
# --------------------------------------------------------------------------- #
BASE_URL = "https://api.openweathermap.org/data/2.5"
ICON_URL = "https://openweathermap.org/img/wn/{code}@2x.png"
TIMEOUT_SEGUNDOS = 10

DIAS_SEMANA = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


class ErroClima(Exception):
    """Erro genérico da aplicação, com mensagem amigável para o usuário."""


class CidadeNaoEncontrada(ErroClima):
    pass


class ErroConexao(ErroClima):
    pass


class RespostaInvalida(ErroClima):
    pass


class ChaveInvalida(ErroClima):
    pass


# --------------------------------------------------------------------------- #
# Chave da API
# --------------------------------------------------------------------------- #
def obter_api_key() -> str | None:
    """Lê a API Key do Streamlit Secrets ou de uma variável de ambiente."""
    try:
        chave = st.secrets.get("OPENWEATHER_API_KEY")
        if chave:
            return str(chave).strip()
    except Exception:
        # Nenhum secrets.toml configurado: segue para a variável de ambiente
        pass

    # Suporte opcional a arquivo .env (python-dotenv)
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass

    chave = os.getenv("OPENWEATHER_API_KEY")
    return chave.strip() if chave else None


# --------------------------------------------------------------------------- #
# Comunicação com a API
# --------------------------------------------------------------------------- #
def requisitar_api(endpoint: str, params: dict) -> dict:
    """Faz a requisição HTTP GET e devolve o JSON, convertendo falhas em ErroClima."""
    url = f"{BASE_URL}/{endpoint}"
    try:
        resposta = requests.get(url, params=params, timeout=TIMEOUT_SEGUNDOS)
    except requests.exceptions.Timeout:
        raise ErroConexao("A API demorou demais para responder. Tente novamente.")
    except requests.exceptions.ConnectionError:
        raise ErroConexao("Não foi possível conectar à API. Verifique sua internet.")
    except requests.exceptions.RequestException as exc:
        raise ErroConexao(f"Erro na requisição: {exc}")

    try:
        dados = resposta.json()
    except ValueError:
        raise RespostaInvalida("A API retornou uma resposta que não é um JSON válido.")

    if resposta.status_code == 404:
        raise CidadeNaoEncontrada("Cidade não encontrada. Confira o nome e tente novamente.")
    if resposta.status_code == 401:
        raise ChaveInvalida("API Key inválida ou ainda não ativada (pode levar algumas horas após o cadastro).")
    if resposta.status_code == 429:
        raise ErroClima("Limite de requisições da API atingido. Aguarde um pouco.")
    if resposta.status_code != 200:
        mensagem = dados.get("message", "erro desconhecido") if isinstance(dados, dict) else "erro desconhecido"
        raise RespostaInvalida(f"A API retornou o código {resposta.status_code}: {mensagem}")

    if not isinstance(dados, dict):
        raise RespostaInvalida("Formato de resposta inesperado da API.")
    return dados


@st.cache_data(ttl=600, show_spinner=False)
def buscar_clima_atual(cidade: str, api_key: str, unidade: str) -> dict:
    """Consulta o endpoint /weather (clima atual)."""
    return requisitar_api(
        "weather",
        {"q": cidade, "appid": api_key, "units": unidade, "lang": "pt_br"},
    )


@st.cache_data(ttl=600, show_spinner=False)
def buscar_previsao(cidade: str, api_key: str, unidade: str) -> dict:
    """Consulta o endpoint /forecast (5 dias, intervalos de 3 horas)."""
    return requisitar_api(
        "forecast",
        {"q": cidade, "appid": api_key, "units": unidade, "lang": "pt_br"},
    )


# --------------------------------------------------------------------------- #
# Tratamento dos dados (JSON -> estruturas Python / DataFrame)
# --------------------------------------------------------------------------- #
def converter_hora_local(timestamp: int, fuso_segundos: int) -> datetime:
    """Converte um timestamp UTC para o horário local da cidade."""
    return datetime.fromtimestamp(timestamp, tz=timezone.utc) + timedelta(seconds=fuso_segundos)


def extrair_clima_atual(dados: dict) -> dict:
    """Extrai os campos relevantes do JSON do clima atual."""
    try:
        fuso = dados.get("timezone", 0)
        return {
            "cidade": dados["name"],
            "pais": dados.get("sys", {}).get("country", ""),
            "temperatura": dados["main"]["temp"],
            "sensacao": dados["main"]["feels_like"],
            "minima": dados["main"]["temp_min"],
            "maxima": dados["main"]["temp_max"],
            "umidade": dados["main"]["humidity"],
            "pressao": dados["main"]["pressure"],
            "vento": dados.get("wind", {}).get("speed", 0),
            "nuvens": dados.get("clouds", {}).get("all", 0),
            "visibilidade": dados.get("visibility"),
            "descricao": dados["weather"][0]["description"].capitalize(),
            "condicao": dados["weather"][0]["main"],
            "icone": dados["weather"][0]["icon"],
            "nascer_sol": converter_hora_local(dados["sys"]["sunrise"], fuso),
            "por_sol": converter_hora_local(dados["sys"]["sunset"], fuso),
            "atualizado": converter_hora_local(dados["dt"], fuso),
        }
    except (KeyError, IndexError, TypeError) as exc:
        raise RespostaInvalida(f"Resposta da API sem o campo esperado: {exc}")


def montar_dataframe_previsao(dados: dict) -> pd.DataFrame:
    """Transforma o JSON da previsão em um DataFrame com um registro a cada 3h."""
    try:
        fuso = dados["city"].get("timezone", 0)
        linhas = []
        for item in dados["list"]:
            linhas.append(
                {
                    "data_hora": converter_hora_local(item["dt"], fuso).replace(tzinfo=None),
                    "temperatura": item["main"]["temp"],
                    "sensacao": item["main"]["feels_like"],
                    "umidade": item["main"]["humidity"],
                    "vento": item.get("wind", {}).get("speed", 0),
                    "prob_chuva": round(item.get("pop", 0) * 100),
                    "chuva_mm": item.get("rain", {}).get("3h", 0.0),
                    "descricao": item["weather"][0]["description"].capitalize(),
                    "icone": item["weather"][0]["icon"],
                }
            )
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise RespostaInvalida(f"Resposta de previsão sem o campo esperado: {exc}")

    if not linhas:
        raise RespostaInvalida("A API não retornou dados de previsão.")

    df = pd.DataFrame(linhas)
    df["dia"] = df["data_hora"].dt.date
    return df


def resumir_por_dia(df: pd.DataFrame) -> pd.DataFrame:
    """Agrupa a previsão por dia: mínima, máxima, chuva e condição predominante."""

    def condicao_do_dia(grupo: pd.DataFrame) -> pd.Series:
        # Usa o registro mais próximo do meio-dia como representante do dia
        meio_dia = (grupo["data_hora"].dt.hour - 12).abs().idxmin()
        return pd.Series(
            {
                "minima": grupo["temperatura"].min(),
                "maxima": grupo["temperatura"].max(),
                "umidade": round(grupo["umidade"].mean()),
                "prob_chuva": grupo["prob_chuva"].max(),
                "chuva_mm": grupo["chuva_mm"].sum(),
                "descricao": grupo.loc[meio_dia, "descricao"],
                "icone": grupo.loc[meio_dia, "icone"].replace("n", "d"),
            }
        )

    resumo = df.groupby("dia").apply(condicao_do_dia, include_groups=False).reset_index()
    return resumo


# --------------------------------------------------------------------------- #
# Gráficos
# --------------------------------------------------------------------------- #
def grafico_temperatura_horaria(df: pd.DataFrame, simbolo: str) -> go.Figure:
    """Linha com a variação prevista de temperatura e sensação térmica (3 em 3h)."""
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df["data_hora"],
            y=df["temperatura"],
            name="Temperatura",
            mode="lines+markers",
            line=dict(color="#e4572e", width=3),
            customdata=df["descricao"],
            hovertemplate="%{x|%d/%m %Hh}<br>%{y:.1f}" + simbolo + "<br>%{customdata}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=df["data_hora"],
            y=df["sensacao"],
            name="Sensação térmica",
            mode="lines",
            line=dict(color="#4c78a8", width=2, dash="dot"),
            hovertemplate="%{x|%d/%m %Hh}<br>Sensação: %{y:.1f}" + simbolo + "<extra></extra>",
        )
    )
    fig.update_layout(
        title="Variação prevista de temperatura (a cada 3 horas)",
        xaxis_title="Data e hora (horário local)",
        yaxis_title=f"Temperatura ({simbolo})",
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        margin=dict(t=80, b=40, l=40, r=20),
    )
    return fig


def grafico_min_max_diario(resumo: pd.DataFrame, simbolo: str) -> go.Figure:
    """Barras com mínima e máxima previstas por dia."""
    rotulos = [formatar_dia(d) for d in resumo["dia"]]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=rotulos, y=resumo["minima"], name="Mínima", marker_color="#4c78a8",
                         text=resumo["minima"].round(0).astype(int), textposition="outside"))
    fig.add_trace(go.Bar(x=rotulos, y=resumo["maxima"], name="Máxima", marker_color="#e4572e",
                         text=resumo["maxima"].round(0).astype(int), textposition="outside"))
    fig.update_layout(
        title="Mínima e máxima previstas por dia",
        yaxis_title=f"Temperatura ({simbolo})",
        barmode="group",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        margin=dict(t=80, b=40, l=40, r=20),
    )
    return fig


def grafico_chuva(df: pd.DataFrame) -> go.Figure:
    """Barras com a probabilidade de chuva a cada 3h."""
    fig = go.Figure(
        go.Bar(
            x=df["data_hora"],
            y=df["prob_chuva"],
            marker_color="#54a24b",
            hovertemplate="%{x|%d/%m %Hh}<br>%{y}%<extra></extra>",
        )
    )
    fig.update_layout(
        title="Probabilidade de chuva (%)",
        yaxis=dict(range=[0, 100], title="%"),
        margin=dict(t=60, b=40, l=40, r=20),
    )
    return fig


# --------------------------------------------------------------------------- #
# Interface
# --------------------------------------------------------------------------- #
def formatar_dia(dia) -> str:
    return f"{DIAS_SEMANA[dia.weekday()]} {dia.strftime('%d/%m')}"


def exibir_clima_atual(clima: dict, simbolo: str, unidade_vento: str) -> None:
    st.subheader(f"📍 {clima['cidade']}, {clima['pais']}")
    st.caption(f"Atualizado em {clima['atualizado']:%d/%m/%Y %H:%M} (horário local)")

    col_icone, col_temp, col_info = st.columns([1, 1.4, 2.6])
    with col_icone:
        st.image(ICON_URL.format(code=clima["icone"]), width=110)
    with col_temp:
        st.markdown(f"<h1 style='margin:0'>{clima['temperatura']:.0f}{simbolo}</h1>", unsafe_allow_html=True)
        st.markdown(f"**{clima['descricao']}**")
        st.caption(f"Mín {clima['minima']:.0f}{simbolo} · Máx {clima['maxima']:.0f}{simbolo}")
    with col_info:
        c1, c2, c3 = st.columns(3)
        c1.metric("Sensação", f"{clima['sensacao']:.1f}{simbolo}")
        c2.metric("Umidade", f"{clima['umidade']}%")
        c3.metric("Vento", f"{clima['vento']:.1f} {unidade_vento}")
        c4, c5, c6 = st.columns(3)
        c4.metric("Pressão", f"{clima['pressao']} hPa")
        c5.metric("Nuvens", f"{clima['nuvens']}%")
        vis = clima["visibilidade"]
        c6.metric("Visibilidade", f"{vis / 1000:.1f} km" if vis is not None else "—")

    st.caption(f"🌅 Nascer do sol: {clima['nascer_sol']:%H:%M} · 🌇 Pôr do sol: {clima['por_sol']:%H:%M}")


def exibir_previsao_diaria(resumo: pd.DataFrame, simbolo: str) -> None:
    st.subheader("📅 Previsão para os próximos dias")
    colunas = st.columns(len(resumo))
    for coluna, (_, dia) in zip(colunas, resumo.iterrows()):
        with coluna:
            st.markdown(f"**{formatar_dia(dia['dia'])}**")
            st.image(ICON_URL.format(code=dia["icone"]), width=64)
            st.markdown(f"{dia['maxima']:.0f}{simbolo} / {dia['minima']:.0f}{simbolo}")
            st.caption(f"{dia['descricao']}\n\n💧 {dia['prob_chuva']:.0f}%")


def exibir_graficos(df: pd.DataFrame, resumo: pd.DataFrame, simbolo: str) -> None:
    st.subheader("📈 Gráficos")
    aba1, aba2, aba3, aba4 = st.tabs(["Temperatura (3h)", "Mín/Máx diária", "Chuva", "Tabela"])
    with aba1:
        st.plotly_chart(grafico_temperatura_horaria(df, simbolo), width="stretch")
    with aba2:
        st.plotly_chart(grafico_min_max_diario(resumo, simbolo), width="stretch")
    with aba3:
        st.plotly_chart(grafico_chuva(df), width="stretch")
    with aba4:
        tabela = df[["data_hora", "temperatura", "sensacao", "umidade", "vento", "prob_chuva", "descricao"]].rename(
            columns={
                "data_hora": "Data/hora",
                "temperatura": f"Temp ({simbolo})",
                "sensacao": f"Sensação ({simbolo})",
                "umidade": "Umidade (%)",
                "vento": "Vento",
                "prob_chuva": "Chuva (%)",
                "descricao": "Condição",
            }
        )
        st.dataframe(tabela, width="stretch", hide_index=True)


def configurar_barra_lateral() -> tuple[str, str]:
    with st.sidebar:
        st.header("⚙️ Opções")
        unidade_rotulo = st.radio("Unidade", ["Celsius (°C)", "Fahrenheit (°F)"])
        st.divider()
        st.caption("Dados: [OpenWeather](https://openweathermap.org/api)")
    unidade = "metric" if unidade_rotulo.startswith("Celsius") else "imperial"
    simbolo = "°C" if unidade == "metric" else "°F"
    return unidade, simbolo


def main() -> None:
    st.set_page_config(page_title="Clima Agora", page_icon="⛅", layout="wide")
    st.title("⛅ Clima Agora")
    st.write("Consulte o clima atual e a previsão dos próximos dias para qualquer cidade.")

    unidade, simbolo = configurar_barra_lateral()
    unidade_vento = "m/s" if unidade == "metric" else "mph"

    api_key = obter_api_key()
    if not api_key:
        st.error(
            "🔑 API Key não configurada. Defina `OPENWEATHER_API_KEY` em "
            "`.streamlit/secrets.toml` ou como variável de ambiente."
        )
        st.stop()

    with st.form("busca"):
        col_campo, col_botao = st.columns([4, 1])
        cidade = col_campo.text_input(
            "Cidade",
            placeholder="Ex.: São Paulo, Rio de Janeiro,BR, London,GB",
            label_visibility="collapsed",
        )
        buscar = col_botao.form_submit_button("🔍 Buscar", width="stretch")

    if buscar:
        st.session_state["cidade"] = cidade.strip()

    cidade = st.session_state.get("cidade", "")
    if not cidade:
        if buscar:
            st.warning("Digite o nome de uma cidade.")
        else:
            st.info("Digite o nome de uma cidade e clique em **Buscar**.")
        return

    try:
        with st.spinner("Consultando a API OpenWeather..."):
            clima = extrair_clima_atual(buscar_clima_atual(cidade, api_key, unidade))
            df = montar_dataframe_previsao(buscar_previsao(cidade, api_key, unidade))
            resumo = resumir_por_dia(df)
    except CidadeNaoEncontrada as erro:
        st.error(f"🏙️ {erro}")
        return
    except ErroConexao as erro:
        st.error(f"📡 Problema de conexão: {erro}")
        return
    except ChaveInvalida as erro:
        st.error(f"🔑 {erro}")
        return
    except RespostaInvalida as erro:
        st.error(f"⚠️ Resposta inválida da API: {erro}")
        return
    except ErroClima as erro:
        st.error(f"⚠️ {erro}")
        return

    exibir_clima_atual(clima, simbolo, unidade_vento)
    st.divider()
    exibir_previsao_diaria(resumo, simbolo)
    st.divider()
    exibir_graficos(df, resumo, simbolo)


if __name__ == "__main__":
    main()
