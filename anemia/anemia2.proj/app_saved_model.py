"""
Anemia Detection & Classification using CBC Data - Streamlit demo
(version that LOADS the model trained in Colab)

Run:
    pip install -r requirements.txt
    streamlit run app_saved_model.py

Needs anemia_model.joblib (exported from the Colab notebook with the export cell)
in the same folder, or you can upload it in the app.
NOTE: this loads a pre-trained model, so it does not do live training.

Added in this version:
  * Upload tab: upload a CSV / Excel file with the 14 CBC parameters and get predictions
  * Normal values tab: reference ranges for men and women for all 14 parameters
  * Anemia types tab: plain-language explanation of every class
  * The predicted class is also explained in plain language right under the result
(For Excel upload, add `openpyxl` to requirements.txt)
"""
import os

import numpy as np
import pandas as pd
import streamlit as st
import joblib
import sklearn

# ----------------------------------------------------------------------------
# Settings (keep these identical to the notebook / report)
# ----------------------------------------------------------------------------
RANDOM_STATE = 42
MODEL_FILE = "anemia_model.joblib"
LWT_CLASS = "Leukemia with thrombocytopenia"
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

# Typical adult reference ranges (non-pregnant). Labs differ slightly.
# Only RBC, HGB and HCT differ between men and women.
NORMAL_RANGES = {
    "WBC":   ("4.0 - 11.0",   "4.0 - 11.0",   "White blood cells - the body's defence (immune) cells"),
    "LYMp":  ("20 - 40",      "20 - 40",      "Share of white cells that are lymphocytes"),
    "NEUTp": ("40 - 70",      "40 - 70",      "Share of white cells that are neutrophils (fight bacteria)"),
    "LYMn":  ("1.0 - 4.8",    "1.0 - 4.8",    "Actual number of lymphocytes"),
    "NEUTn": ("1.8 - 7.7",    "1.8 - 7.7",    "Actual number of neutrophils"),
    "RBC":   ("4.5 - 5.9",    "4.1 - 5.1",    "Red blood cells - the cells that carry oxygen"),
    "HGB":   ("13.5 - 17.5",  "12.0 - 15.5",  "Hemoglobin - the protein in red cells that carries oxygen"),
    "HCT":   ("41 - 53",      "36 - 46",      "Hematocrit - % of blood volume made of red cells"),
    "MCV":   ("80 - 100",     "80 - 100",     "Average SIZE of a red cell"),
    "MCH":   ("27 - 33",      "27 - 33",      "Average amount of hemoglobin in one red cell"),
    "MCHC":  ("32 - 36",      "32 - 36",      "How concentrated the hemoglobin is inside red cells (colour)"),
    "PLT":   ("150 - 450",    "150 - 450",    "Platelets - help the blood to clot"),
    "PDW":   ("9 - 17",       "9 - 17",       "Platelet distribution width - how varied platelet sizes are"),
    "PCT":   ("0.15 - 0.40",  "0.15 - 0.40",  "Plateletcrit - % of blood volume made of platelets"),
}

# Full forms of the 14 parameters
FULL_FORMS = {
    "WBC":   "White Blood Cell count",
    "LYMp":  "Lymphocyte percentage",
    "NEUTp": "Neutrophil percentage",
    "LYMn":  "Lymphocyte number (absolute count)",
    "NEUTn": "Neutrophil number (absolute count)",
    "RBC":   "Red Blood Cell count",
    "HGB":   "Hemoglobin",
    "HCT":   "Hematocrit",
    "MCV":   "Mean Corpuscular Volume",
    "MCH":   "Mean Corpuscular Hemoglobin",
    "MCHC":  "Mean Corpuscular Hemoglobin Concentration",
    "PLT":   "Platelet count",
    "PDW":   "Platelet Distribution Width",
    "PCT":   "Plateletcrit",
}

# Plain-language explanations of each class (keys are lower-case for matching)
EXPLANATIONS = {
    "healthy": {
        "title": "Healthy",
        "simple": "All the blood values are in the normal zone. There is no sign of anemia or a blood disorder in these 14 parameters.",
        "cbc": "HGB, RBC, MCV, MCH, MCHC, WBC and platelets are all within their normal ranges.",
        "causes": "Not applicable.",
        "say": "The blood count looks normal, so the model finds nothing abnormal.",
    },
    "iron deficiency anemia": {
        "title": "Iron Deficiency Anemia",
        "simple": "The body does not have enough iron to make hemoglobin. So it makes red cells that are small and pale, and they carry less oxygen. It is the most common type of anemia in the world.",
        "cbc": "Low HGB, low MCV (small cells), low MCH and low MCHC (pale cells).",
        "causes": "Not enough iron in the diet, blood loss (heavy periods, stomach ulcers, piles), poor iron absorption, pregnancy.",
        "say": "Think of it as a factory with no raw material: without iron, the factory (bone marrow) can only produce small, pale red cells.",
    },
    "other microcytic anemia": {
        "title": "Other Microcytic Anemia",
        "simple": "The red cells are smaller than normal (microcytic), but the cause is not simple iron deficiency. The dataset groups these as 'other'.",
        "cbc": "Low MCV (small cells) with low or borderline HGB. The red cell count (RBC) can stay relatively high.",
        "causes": "Typical examples are thalassemia trait (an inherited condition) and some chronic diseases. The dataset does not say which causes are included, so keep the explanation general.",
        "say": "Same small red cells as iron deficiency, but iron is not the main reason.",
    },
    "macrocytic anemia": {
        "title": "Macrocytic Anemia",
        "simple": "The red cells are bigger than normal (macrocytic), but there are too few of them. The cells do not mature properly in the bone marrow, so large, immature cells come out.",
        "cbc": "High MCV (above about 100 fL) with low HGB and low RBC.",
        "causes": "Vitamin B12 or folate deficiency, heavy alcohol use, liver disease, an underactive thyroid, some medicines.",
        "say": "The trucks are too big and too few: the cells are oversized because they could not divide and mature properly.",
    },
    "normocytic normochromic anemia": {
        "title": "Normocytic Normochromic Anemia",
        "simple": "The red cells are normal in size and colour, but there are fewer of them, so hemoglobin is low. The cells look fine; there just are not enough.",
        "cbc": "Low HGB and low RBC, with normal MCV, MCH and MCHC.",
        "causes": "Long-term (chronic) diseases and inflammation, kidney disease, sudden blood loss, bone marrow problems.",
        "say": "Good-quality trucks, but not enough of them on the road.",
    },
    "normocytic hypochromic anemia": {
        "title": "Normocytic Hypochromic Anemia",
        "simple": "The red cells are still normal in size, but they are paler than normal because each cell holds less hemoglobin.",
        "cbc": "Low HGB with normal MCV, but low MCHC (and often low MCH).",
        "causes": "Often an early stage of iron deficiency (before the cells shrink) or a mix of causes.",
        "say": "The trucks are the normal size, but they are only partly loaded.",
    },
    "leukemia": {
        "title": "Leukemia",
        "simple": "A cancer of the blood-forming tissue (bone marrow). It makes a large number of abnormal white blood cells that do not work properly. These crowd out the normal red cells and platelets.",
        "cbc": "WBC is usually very high (sometimes low) and the lymphocyte or neutrophil values are abnormal. HGB and RBC may be low because the marrow is crowded.",
        "causes": "Not caused by a simple deficiency. A blood count can only suggest it; confirmation needs a blood smear and a bone marrow test.",
        "say": "The factory has been taken over by faulty white cells, so the normal cells cannot be made properly.",
    },
    "leukemia with thrombocytopenia": {
        "title": "Leukemia with Thrombocytopenia",
        "simple": "The leukemia pattern together with a low platelet count. Low platelets means the blood does not clot well, so there is a risk of easy bruising and bleeding.",
        "cbc": "Abnormal WBC (as in leukemia) plus low PLT (below 150).",
        "causes": "Abnormal cells in the marrow crowd out the platelet-making cells. This is a rare class in the dataset, so the model is less reliable for it.",
        "say": "Leukemia plus too few platelets. It is rare in our data, so we treat this prediction with extra caution.",
    },
    "thrombocytopenia": {
        "title": "Thrombocytopenia",
        "simple": "The platelet count is low. This is not an anemia: it is a problem with platelets, the cells that help the blood clot.",
        "cbc": "Low PLT (below 150 x10^3/uL) and often a low PCT; the red cell values are usually normal.",
        "causes": "Viral infections such as dengue, immune causes (ITP), some medicines, liver disease, bone marrow problems.",
        "say": "Not enough clotting cells, so bleeding takes longer to stop.",
    },
}

st.set_page_config(page_title="Anemia Classifier (CBC)", page_icon="🩸", layout="wide")
st.markdown(
    """
    <style>
    /* Base text: paragraphs, markdown, captions */
    html, body, .stApp, .stMarkdown p, .stMarkdown li {
        font-size: 20px;
    }

    /* Title and subheaders */
    h1 { font-size: 3rem !important; }
    h2, h3 { font-size: 2.2rem !important; }

    /* Labels above each number input */
    [data-testid="stWidgetLabel"] p {
        font-size: 1.2rem !important;
        font-weight: 600;
    }

    /* The number typed inside the inputs */
    [data-testid="stNumberInput"] input {
        font-size: 1.2rem !important;
    }

    /* Predict button text */
    .stButton button p, [data-testid="stFormSubmitButton"] button p {
        font-size: 1.3rem !important;
    }

    /* Success / warning / info boxes */
    [data-testid="stAlert"] p {
        font-size: 1.2rem !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ----------------------------------------------------------------------------
# Data + model
# ----------------------------------------------------------------------------
def load_bundle():
    """Load the model bundle exported from Colab (from disk, or via upload)."""
    if os.path.exists(MODEL_FILE):
        return joblib.load(MODEL_FILE)
    st.warning(f"`{MODEL_FILE}` not found next to this file. Upload it to continue.")
    up = st.file_uploader("Upload anemia_model.joblib", type="joblib")
    if up is None:
        st.stop()
    return joblib.load(up)


def predict(pipe, classes, w_lwt, row: pd.DataFrame):
    """Return (predicted label, raw probabilities Series, weight_changed_prediction)."""
    proba = pipe.predict_proba(row)[0]
    raw_idx = int(np.argmax(proba))

    weighted = proba.copy()
    weighted[classes.index(LWT_CLASS)] *= w_lwt          # same weight as in the report
    final_idx = int(np.argmax(weighted))

    probs = pd.Series(proba, index=classes).sort_values(ascending=False)
    return classes[final_idx], probs, final_idx != raw_idx, classes[raw_idx]


# ----------------------------------------------------------------------------
# Helpers for the new features
# ----------------------------------------------------------------------------
def get_explanation(label: str):
    return EXPLANATIONS.get(str(label).strip().lower())


def show_explanation(label: str):
    """Plain-language explanation of one class."""
    info = get_explanation(label)
    if info is None:
        return
    with st.expander(f"What does '{info['title']}' mean? (plain language)", expanded=True):
        st.markdown(f"**In simple words:** {info['simple']}")
        st.markdown(f"**What the blood test shows:** {info['cbc']}")
        st.markdown(f"**Common causes:** {info['causes']}")
        st.markdown(f"**Easy way to say it:** {info['say']}")


def show_result(values: dict):
    """Run the prediction for one set of 14 values and display everything.
    Same output as the original app, plus the plain-language explanation."""
    row = pd.DataFrame([values])[FEATURES]

    # Soft consistency check: HCT should be roughly RBC x MCV / 10
    expected_hct = values["RBC"] * values["MCV"] / 10
    if expected_hct > 0 and abs(values["HCT"] - expected_hct) / expected_hct > 0.15:
        st.warning(
            f"HCT ({values['HCT']:.1f}) differs from RBC x MCV / 10 ({expected_hct:.1f}) "
            "by more than 15%. Please check the entered values for typing errors."
        )

    label, probs, weight_changed, raw_label = predict(pipe, classes, W_LWT, row)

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

    show_explanation(label)


def read_uploaded(file) -> pd.DataFrame:
    name = file.name.lower()
    if name.endswith(".csv"):
        return pd.read_csv(file)
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(file)
    raise ValueError("Unsupported file type. Upload a .csv or .xlsx file.")


def match_columns(df: pd.DataFrame):
    """Case-insensitive column matching. Returns (clean_df, missing_columns)."""
    lookup = {str(c).strip().lower(): c for c in df.columns}
    chosen, missing = {}, []
    for f in FEATURES:
        if f.lower() in lookup:
            chosen[f] = lookup[f.lower()]
        else:
            missing.append(f)
    if missing:
        return None, missing
    clean = df[[chosen[f] for f in FEATURES]].copy()
    clean.columns = FEATURES
    return clean, []


def predict_table(X: pd.DataFrame) -> pd.DataFrame:
    """Predict every row of an uploaded table. Bad rows are skipped with a note."""
    X = X.apply(pd.to_numeric, errors="coerce")
    out_rows = []
    for idx, r in X.iterrows():
        note = ""
        if r.isna().any():
            note = "Missing or non-numeric value - skipped"
        else:
            bad = [f for f in FEATURES if not (BOUNDS[f][0] <= r[f] <= BOUNDS[f][1])]
            if bad:
                note = "Outside allowed range: " + ", ".join(bad) + " - skipped"
        if note:
            out_rows.append({"Row": idx + 1, "Predicted class": None,
                             "Confidence": None, "Second choice": None, "Note": note})
            continue
        label, probs, _, _ = predict(pipe, classes, W_LWT, pd.DataFrame([r])[FEATURES])
        gap = float(probs.iloc[0] - probs.iloc[1])
        out_rows.append({
            "Row": idx + 1,
            "Predicted class": label,
            "Confidence": float(probs.iloc[0]),
            "Second choice": probs.index[1],
            "Note": "Close call" if gap < CLOSE_CALL_GAP else "",
        })
    return pd.DataFrame(out_rows)


# ----------------------------------------------------------------------------
# UI
# ----------------------------------------------------------------------------
st.title("🩸 Anemia Detection & Classification from CBC Data")
# st.caption("MCA Mini Project - Random Forest + SMOTE model trained in Colab and loaded from a saved file.")

# st.error(
#     "**Educational demo only - not a diagnostic tool.** "
#     "Results must not be used for medical decisions. "
#     "Rare classes (Leukemia with thrombocytopenia, Macrocytic anemia) are learned from "
#     "only 11 and 16 patients, so predictions for them are uncertain."
# )

bundle = load_bundle()
pipe = bundle["model"]
classes = list(bundle["classes"])
medians = pd.Series(bundle["medians"])
counts = pd.Series(bundle["counts"])
n_rows = bundle["n_rows"]
W_LWT = float(bundle["w_lwt"])

if bundle.get("features") != FEATURES:
    st.error("The model's feature list does not match this app. Re-export it from Colab.")
    st.stop()

# saved_ver = bundle.get("sklearn_version")
# if saved_ver and saved_ver != sklearn.__version__:
#     st.warning(
#         f"Model was saved with scikit-learn {saved_ver} but this computer has "
#         f"{sklearn.__version__}. If predictions fail, install the same version: "
#         f"pip install scikit-learn=={saved_ver}"
#     )

# with st.sidebar:
#     st.header("Model info")
#     st.write(f"Training rows: **{n_rows}**")
#     st.write("Algorithm: Random Forest (100 trees) with SMOTE (k=5)")
#     st.write(f"LwT decision weight: **{W_LWT}**")
#     st.subheader("Samples per class")
#     st.dataframe(counts.rename("count"))

tab_manual, tab_upload, tab_normal, tab_types = st.tabs(
    ["Enter values", "Upload file", "Normal values", "Anemia types explained"]
)

# ---------------------------------------------------------------- Tab 1: manual entry (original form)
with tab_manual:
    st.subheader("Enter CBC values")
    # st.write("Defaults are the dataset medians. Values outside the allowed range are rejected.")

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
        show_result(values)

# ---------------------------------------------------------------- Tab 2: upload a file
with tab_upload:
    st.subheader("Upload a file with the 14 CBC parameters")
    st.write(
        "Upload a **.csv** or **.xlsx** file with one row per patient. "
        "It must have these 14 columns (the column names are not case-sensitive):"
    )
    st.code(", ".join(FEATURES))
    st.write("Use the units shown below:")
    st.caption(", ".join(f"{f}: {UNITS[f]}" for f in FEATURES))

    template = pd.DataFrame([medians[FEATURES].round(2).to_dict()])
    st.download_button(
        "Download a sample template (CSV)",
        template.to_csv(index=False),
        file_name="cbc_template.csv",
        mime="text/csv",
    )

    up_file = st.file_uploader("Choose a CSV or Excel file", type=["csv", "xlsx", "xls"],
                               key="cbc_file")
    if up_file is not None:
        try:
            raw = read_uploaded(up_file)
        except Exception as e:
            st.error(f"Could not read the file: {e}")
            raw = None

        if raw is not None:
            X_up, missing = match_columns(raw)
            if missing:
                st.error("These required columns are missing: " + ", ".join(missing))
            elif len(X_up) == 0:
                st.error("The file has no rows.")
            else:
                result = predict_table(X_up)
                st.success(f"Processed {len(result)} row(s).")
                st.dataframe(
                    result.style.format({"Confidence": "{:.1%}"}, na_rep=""),
                    use_container_width=True,
                )
                st.download_button(
                    "Download results (CSV)",
                    result.to_csv(index=False),
                    file_name="anemia_predictions.csv",
                    mime="text/csv",
                )

                valid_rows = result.loc[result["Predicted class"].notna(), "Row"].tolist()
                if valid_rows:
                    st.markdown("---")
                    st.write("See the full result and explanation for one row:")
                    pick = st.selectbox("Row number", valid_rows, key="row_pick")
                    chosen = X_up.apply(pd.to_numeric, errors="coerce").iloc[int(pick) - 1]
                    show_result({f: float(chosen[f]) for f in FEATURES})

# ---------------------------------------------------------------- Tab 3: normal values
with tab_normal:
    st.subheader("Normal values (adults)")
    st.write(
        "Typical reference ranges for non-pregnant adults. Exact limits vary slightly "
        "between labs, so quote a hematology reference or lab table in the report. "
        "Only **RBC, HGB and HCT** differ between men and women."
    )
    normal_df = pd.DataFrame(
        [
            {
                "Parameter": f,
                "Unit": UNITS[f],
                "Male": NORMAL_RANGES[f][0],
                "Female": NORMAL_RANGES[f][1],
                "What it measures": NORMAL_RANGES[f][2],
            }
            for f in FEATURES
        ]
    )
    st.dataframe(normal_df, hide_index=True, use_container_width=True)
    st.caption(
        "PDW and PCT are the least standardised, because ranges depend on the analyzer. "
        "Children, older adults and pregnant women have different ranges."
    )

# ---------------------------------------------------------------- Tab 4: anemia types explained
with tab_types:
    st.subheader("Anemia types explained in simple words")
    st.markdown("**Full forms of the 14 CBC parameters**")
    st.dataframe(
        pd.DataFrame(
            [{"Short form": f, "Full form": FULL_FORMS[f]} for f in FEATURES]
        ),
        hide_index=True,
        use_container_width=True,
    )
    for key, info in EXPLANATIONS.items():
        with st.expander(info["title"]):
            st.markdown(f"**In simple words:** {info['simple']}")
            st.markdown(f"**What the blood test shows:** {info['cbc']}")
            st.markdown(f"**Common causes:** {info['causes']}")
            st.markdown(f"**Easy way to say it:** {info['say']}")