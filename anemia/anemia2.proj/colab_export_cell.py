# ---------------------------------------------------------------
# Run this as ONE new cell at the END of your Colab notebook,
# after X, y_enc, le and RANDOM_STATE already exist.
# It trains the final model on ALL the data (SMOTE + Random Forest)
# and saves everything the app needs into anemia_model.joblib.
# ---------------------------------------------------------------
import joblib, sklearn
import pandas as pd
from imblearn.pipeline import Pipeline
from imblearn.over_sampling import SMOTE
from sklearn.ensemble import RandomForestClassifier

W_LWT = 2.0                      # same decision weight you report
FEATURES = list(X.columns)       # must be the 14 CBC columns, in the same order

final_pipe = Pipeline([
    ("smote", SMOTE(k_neighbors=5, random_state=RANDOM_STATE)),
    ("clf", RandomForestClassifier(n_estimators=100, random_state=RANDOM_STATE)),
])
final_pipe.fit(X[FEATURES], y_enc)

bundle = {
    "model": final_pipe,
    "classes": list(le.classes_),
    "features": FEATURES,
    "medians": X[FEATURES].median().to_dict(),
    "counts": pd.Series(le.inverse_transform(y_enc)).value_counts().to_dict(),
    "n_rows": int(len(X)),
    "w_lwt": W_LWT,
    "sklearn_version": sklearn.__version__,
}
joblib.dump(bundle, "anemia_model.joblib")
print("Saved. scikit-learn version in Colab:", sklearn.__version__)

# Download the file to your computer
from google.colab import files
files.download("anemia_model.joblib")
