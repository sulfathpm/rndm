"""
Anemia Detection & Classification using CBC Data - Streamlit demo

Run:
    pip install -r requirements.txt
    streamlit run app.py

Place diagnosed_cbc_data_v4.csv in the same folder as this file
(or upload it in the app when asked).

The model is TRAINED LIVE when the app starts (no pretrained / pickled model),
using the same pipeline as the notebook:
    duplicate removal -> SMOTE (k=5) -> Random Forest (100 trees, random_state=42)
trained once on ALL the data, plus the CV-chosen decision weight for the
'Leukemia with thrombocytopenia' class (W_LWT).
"""
import os

import numpy as np
import pandas as pd
import streamlit as st
from imblearn.over_sampling import SMOTE
from imblearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import LabelEncoder

# ----------------------------------------------------------------------------
# Settings (keep these identical to the notebook / report)
# ----------------------------------------------------------------------------
RANDOM_STATE = 42
DATA_FILE = "diagnosed_cbc_data_v4.csv"
LWT_CLASS = "Leukemia with thrombocytopenia"
W_LWT = 2.0          # decision weight on the LwT probability (chosen by repeated CV)
CLOSE_CALL_GAP = 0.15  # warn if top-2 probabilities are closer than this

FEATURES = ["WBC", "LYMp", "NEUTp", "LYMn", "NEUTn", "RBC", "HGB",
            "HCT", "MCV", "MCH", "MCHC", "PLT", "PDW", "PCT"]

# Generous physiological limits (same as notebook cell 20)
BOUNDS = {
    "WBC": (0.0, 30.0), "LYMp": (0.0, 100.0), "NEUTp": (0.0, 100.0),
    "LYMn": (0.0, 20.0), "NEUTn": (0.0, 25.0), "RBC": (0.0, 8.0),
    "HGB": (0.0, 25.0), "HCT": (0.0, 100.0), "MCV": (0.0, 150.0),
    "MCH": (0.0, 200.0), "MCHC": (0.0, 50.0), "PLT": (0.0, 1000.0),
    "PDW": (0.0, 30.0), "PCT": (0.0, 5.0),
}

UNITS = {
    "WBC": "x10^3/uL", "LYMp": "%", "NEUTp": "%", "LYMn": "x10^3/uL",
    "NEUTn": "x10^3/uL", "RBC": "x10^6/uL", "HGB": "g/dL", "HCT": "%",
    "MCV": "fL", "MCH": "pg", "MCHC": "g/dL", "PLT": "x10^3/uL",
    "PDW": "fL", "PCT": "%",
}

st.set_page_config(page_title="Anemia Classifier (CBC)", page_icon="🩸", layout="wide")


# ----------------------------------------------------------------------------
# Data + model
# ----------------------------------------------------------------------------
def load_data():
    """Load the CSV from disk, or ask the user to upload it."""
    if os.path.exists(DATA_FILE):
        return pd.read_csv(DATA_FILE)
    st.warning(f"`{DATA_FILE}` not found next to app.py. Upload it to continue.")
    up = st.file_uploader("Upload diagnosed_cbc_data_v4.csv", type="csv")
    if up is None:
        st.stop()
    return pd.read_csv(up)


@st.cache_resource(show_spinner="Training the model on the dataset (live)...")
def train(df: pd.DataFrame):
    df = df.drop_duplicates().reset_index(drop=True)      # same as notebook (1,281 -> 1,232)
    X = df[FEATURES]
    le = LabelEncoder()
    y = le.fit_transform(df["Diagnosis"])

    # Final model: SMOTE + Random Forest fitted ONCE on all data.
    # (Performance figures in the report come from CV / repeated splits, not from this fit.)
    pipe = Pipeline([
        ("smote", SMOTE(k_neighbors=5, random_state=RANDOM_STATE)),
        ("clf", RandomForestClassifier(n_estimators=100, random_state=RANDOM_STATE)),
    ])
    pipe.fit(X, y)

    medians = X.median()
    counts = df["Diagnosis"].value_counts()
    return pipe, le, medians, counts, len(df)


def predict(pipe, le, row: pd.DataFrame):
    """Return (predicted label, raw probabilities Series, weight_changed_prediction)."""
    proba = pipe.predict_proba(row)[0]
    classes = list(le.classes_)
    raw_idx = int(np.argmax(proba))

    weighted = proba.copy()
    weighted[classes.index(LWT_CLASS)] *= W_LWT          # same weight as in the report
    final_idx = int(np.argmax(weighted))

    probs = pd.Series(proba, index=classes).sort_values(ascending=False)
    return classes[final_idx], probs, final_idx != raw_idx, classes[raw_idx]


# ----------------------------------------------------------------------------
# UI
# ----------------------------------------------------------------------------
st.title("🩸 Anemia Detection & Classification from CBC Data")
# st.caption("")

# st.error(
#     "**Educational demo only - not a diagnostic tool.** "
#     "Results must not be used for medical decisions. "
#     "Rare classes (Leukemia with thrombocytopenia, Macrocytic anemia) are learned from "
#     "only 11 and 16 patients, so predictions for them are uncertain."
# )

df_raw = load_data()
missing = [c for c in FEATURES + ["Diagnosis"] if c not in df_raw.columns]
if missing:
    st.error(f"The CSV is missing columns: {missing}")
    st.stop()

pipe, le, medians, counts, n_rows = train(df_raw)

with st.sidebar:
    # st.header("Model info")
    # st.write(f"Training rows (after duplicate removal): **{n_rows}**")
    # st.write("Algorithm: Random Forest (100 trees) with SMOTE (k=5)")
    # st.write(f"LwT decision weight: **{W_LWT}**")
    # st.subheader("Samples per class")
    # st.dataframe(counts.rename("count"))
    pass

st.subheader("Enter CBC values")
st.write("Defaults are the dataset medians. Values outside the allowed range are rejected.")

with st.form("cbc_form"):
    cols = st.columns(3)
    values = {}
    for i, feat in enumerate(FEATURES):
        lo, hi = BOUNDS[feat]
        with cols[i % 3]:
            values[feat] = st.number_input(
                f"{feat} ({UNITS[feat]})",
                min_value=float(lo), max_value=float(hi),
                value=float(np.clip(medians[feat], lo, hi)),
                step=0.1, format="%.2f",
            )
    submitted = st.form_submit_button("Predict", type="primary")

if submitted:
    row = pd.DataFrame([values])[FEATURES]

    # Soft consistency check: HCT should be roughly RBC x MCV / 10
    expected_hct = values["RBC"] * values["MCV"] / 10
    if expected_hct > 0 and abs(values["HCT"] - expected_hct) / expected_hct > 0.15:
        st.warning(
            f"HCT ({values['HCT']:.1f}) differs from RBC x MCV / 10 ({expected_hct:.1f}) "
            "by more than 15%. Please check the entered values for typing errors."
        )

    label, probs, weight_changed, raw_label = predict(pipe, le, row)

    st.subheader("Result")
    st.success(f"Predicted class: **{label}**")

    top3 = probs.head(3)
    gap = float(top3.iloc[0] - top3.iloc[1])
    if gap < CLOSE_CALL_GAP:
        st.warning(
            f"Close call: the top two classes ({top3.index[0]} and {top3.index[1]}) "
            f"differ by only {gap:.2f} in probability."
        )
    if weight_changed:
        st.info(
            f"The raw model's top class was **{raw_label}**; the LwT decision weight "
            f"(x{W_LWT}) changed the final prediction to **{label}**."
        )

    st.write("Top 3 class probabilities (raw model output):")
    st.bar_chart(top3)
    st.dataframe(
        top3.rename("probability").to_frame().style.format("{:.1%}"),
    )
