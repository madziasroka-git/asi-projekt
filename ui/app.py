"""Formularz Iranian Churn — klient HTTP usługi predykcji."""

import math
import os

import httpx
import streamlit as st


def main() -> None:
    st.set_page_config(page_title="Predykcja odejścia klienta", page_icon="📊")
    st.title("Predykcja odejścia klienta")
    st.write("Wprowadź dane klienta, aby oszacować prawdopodobieństwo jego odejścia.")

    api_url = os.environ.get("API_URL", "").strip()
    api_key = os.environ.get("API_KEY", "")
    configured = bool(api_url and api_key)
    if not configured:
        st.error(
            "Brakuje konfiguracji połączenia. Administrator powinien ustawić API_URL i API_KEY."
        )

    with st.form("prediction"):
        usage, account = st.columns(2)
        with usage:
            failures = st.number_input("Liczba nieudanych połączeń", min_value=0, step=1)
            seconds = st.number_input("Czas korzystania z usług (sekundy)", min_value=0, step=1)
            calls = st.number_input("Liczba użyć usług", min_value=0, step=1)
            sms = st.number_input("Liczba SMS-ów", min_value=0, step=1)
            numbers = st.number_input("Liczba różnych wybieranych numerów", min_value=0, step=1)
        with account:
            subscription = st.number_input("Długość abonamentu (miesiące)", min_value=0, step=1)
            complaints = st.selectbox(
                "Czy klient składał reklamację?",
                [0, 1],
                format_func=lambda value: ["Nie", "Tak"][value],
            )
            tariff = st.selectbox("Plan taryfowy (kod)", [1, 2])
            status = st.selectbox("Status klienta (kod)", [1, 2])
            age = st.selectbox("Grupa wiekowa (kod)", [1, 2, 3, 4, 5])
            charge = st.selectbox("Poziom opłat (kod)", list(range(11)))
        submitted = st.form_submit_button("Wykonaj predykcję", disabled=not configured)

    if not submitted:
        return

    payload = {
        "Call Failure": int(failures),
        "Subscription Length": int(subscription),
        "Seconds of Use": int(seconds),
        "Frequency of use": int(calls),
        "Frequency of SMS": int(sms),
        "Distinct Called Numbers": int(numbers),
        "Complains": complaints,
        "Tariff Plan": tariff,
        "Status": status,
        "Age Group": age,
        "Charge Amount": charge,
    }
    try:
        with st.spinner("Obliczanie predykcji…"):
            response = httpx.post(
                api_url.rstrip("/") + "/predict",
                json=payload,
                headers={"X-API-Key": api_key},
                timeout=15,
            )
        response.raise_for_status()
        result = response.json()
        prediction = result["prediction"]
        probability = result["probability"]
        model_version = result["model_version"]
        if (
            type(prediction) is not int
            or prediction not in (0, 1)
            or type(probability) not in (int, float)
            or not math.isfinite(probability)
            or not 0 <= probability <= 1
            or not isinstance(model_version, str)
            or not model_version.strip()
        ):
            raise ValueError("Niepoprawny format odpowiedzi.")
    except httpx.TimeoutException:
        st.error(
            "API nie odpowiedziało w ciągu 15 sekund. Sprawdź dostępność usługi przed ponowieniem."
        )
        return
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 401:
            st.error(
                "API odrzuciło token dostępu. Administrator powinien sprawdzić konfigurację API_KEY."
            )
        elif error.response.status_code == 422:
            st.error("API odrzuciło dane formularza. Sprawdź zgodność formularza z kontraktem API.")
        else:
            st.error("API zgłosiło błąd podczas obsługi predykcji.")
        return
    except httpx.RequestError:
        st.error("Nie udało się połączyć z API. Sprawdź, czy usługa jest uruchomiona.")
        return
    except (ValueError, KeyError, TypeError):
        st.error("API zwróciło niepoprawną odpowiedź.")
        return

    st.subheader("Wynik")
    label = "Odejdzie" if prediction == 1 else "Pozostanie"
    st.write(f"Przewidywana etykieta: **{label} ({prediction})**")
    st.metric("Prawdopodobieństwo odejścia — klasa 1", f"{probability:.1%}")
    st.caption(f"Wersja modelu: {model_version}")


if __name__ == "__main__":
    main()
