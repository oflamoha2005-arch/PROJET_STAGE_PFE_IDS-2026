import streamlit as st
import numpy as np
import pandas as pd
import joblib
import os
import matplotlib.pyplot as plt
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

# ========================================================
# 1. CONFIGURATION & LOAD MODEL
# ========================================================
# Critical Fix: Removing all scaling logic as model was trained on raw values.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

@st.cache_resource
def load_artifacts():
    """
    Load only the trained ML model. Scalers are removed 
    because they were not used in the final training pipeline.
    """
    try:
        model_path = os.path.join(BASE_DIR, "model.pkl")
        model = joblib.load(model_path)
        return model, True
    except Exception as e:
        return None, False

model, model_loaded = load_artifacts()

# ========================================================
# 2. DYNAMIC FEATURE ALIGNMENT (CRITICAL)
# ========================================================
# Mapping human labels to technical names for manual entry
FEATURE_LABEL_TO_NAME = {
    "PHOS ACID FLOW 29": "INPUT_PHOS_ACID_FLOW_29",
    "INLET PRESSURE": "INPUT_INLET_PRESSURE",
    "AGITATOR TEMPERATURE": "AGITATOR_TEMPERATURE",
    "PHOS ACID FLOW 54": "INPUT_PHOS_ACID_FLOW_54",
    "WASHING LIQUID FLOW": "WASHING_LIQUID_FLOW",
    "SULF ACID FLOW": "INPUT_SULF_ACID_FLOW",
    "SLURRY TEMPERATURE": "SLURRY_TEMPERATURE",
    "NH3 FLOW": "INPUT_NH3_FLOW",
    "TOTAL PUMP SLURRY FLOW": "TOTAL_PUMP_SLURRY_FLOW"
}

TARGET_COL = "PN RM"

if model_loaded and hasattr(model, 'feature_names_in_'):
    # EXACT features and order used during .fit() in Jupyter
    ALL_FEATURES = list(model.feature_names_in_)
else:
    # Fallback to the 9 primary industrial features
    ALL_FEATURES = list(FEATURE_LABEL_TO_NAME.values())

# ========================================================
# 3. UI SETUP
# ========================================================
st.set_page_config(page_title="PN RM Prediction App", layout="wide")
st.title("🏭 Industrial Process Prediction System")

if not model_loaded:
    st.error("❌ ERROR: model.pkl not found. Please upload it to the app directory.")
    st.stop()
else:
    st.success("✅ Model loaded successfully (Inference on Raw Features)!")

# Diagnostics Sidebar
with st.sidebar.expander("🔍 Pipeline Diagnostics", expanded=True):
    st.write("**Model Expected Features:**")
    st.code(ALL_FEATURES)
    st.info("⚠️ Note: Scaling is DISABLED to match Jupyter training logic.")

# ========================================================
# 4. PREPROCESSING PIPELINE
# ========================================================
def preprocess_pipeline(df):
    """
    Prepares raw features for prediction.
    - Matches column names
    - Enforces exact feature order
    - Automatically engineers Hour/DayOfWeek if the model expects them
    """
    X = df.copy()
    
    # 1. Column Name Normalization
    for label, tech_name in FEATURE_LABEL_TO_NAME.items():
        if label in X.columns and tech_name not in X.columns:
            X = X.rename(columns={label: tech_name})
            
    # 2. FEATURE ENGINEERING: Hour & DayOfWeek (if model expects them)
    # We look for common timestamp column names
    timestamp_col = next((c for c in X.columns if c.lower() in ["datetime", "timestamp", "date", "time"]), None)
    
    if timestamp_col:
        try:
            X[timestamp_col] = pd.to_datetime(X[timestamp_col])
            if "Hour" in ALL_FEATURES:
                X["Hour"] = X[timestamp_col].dt.hour
            if "DayOfWeek" in ALL_FEATURES:
                X["DayOfWeek"] = X[timestamp_col].dt.dayofweek
        except Exception as e:
            st.warning(f"Could not parse timestamp from {timestamp_col}: {e}")

    # Fallback for manual entry or missing timestamp
    if "Hour" in ALL_FEATURES and "Hour" not in X.columns:
        X["Hour"] = 12 # Default to noon
    if "DayOfWeek" in ALL_FEATURES and "DayOfWeek" not in X.columns:
        X["DayOfWeek"] = 0 # Default to Monday

    # 3. Data Leakage Check
    if TARGET_COL in X.columns:
        X_only_features = X.drop(columns=[TARGET_COL])
    else:
        X_only_features = X

    # 4. Strict Feature Selection and Ordering
    try:
        X_features = X_only_features[ALL_FEATURES]
    except KeyError as e:
        missing = [f for f in ALL_FEATURES if f not in X_only_features.columns]
        st.error(f"❌ Missing Features for Model: {missing}")
        return None
    
    # 5. Filter Rows with Missing Values
    X_clean = X_features.dropna()
    
    if X_clean.empty:
        return None
    
    return X_clean

# ========================================================
# 5. MAIN APP INTERFACE
# ========================================================
mode = st.sidebar.radio("Input Mode", ["Manual Entry", "CSV Upload"])

if mode == "Manual Entry":
    st.subheader("📝 Manual Entry Mode")
    with st.form("manual_entry"):
        col1, col2, col3 = st.columns(3)
        inputs = {}
        labels = list(FEATURE_LABEL_TO_NAME.keys())
        
        for i, label in enumerate(labels):
            target_col = FEATURE_LABEL_TO_NAME[label]
            if target_col in ALL_FEATURES:
                with [col1, col2, col3][i % 3]:
                    inputs[target_col] = st.number_input(label, value=0.0, format="%.4f")
            
        submitted = st.form_submit_button("Predict")
        if submitted:
            df_manual = pd.DataFrame([inputs])
            X_clean = preprocess_pipeline(df_manual)
            if X_clean is not None:
                prediction = model.predict(X_clean)[0]
                st.metric("Predicted PN RM", f"{prediction:.4f}")

else:
    st.subheader("📂 CSV Batch Prediction")
    uploaded_file = st.file_uploader("Upload industrial CSV", type=["csv"])
    
    if uploaded_file:
        df = pd.read_csv(uploaded_file)
        st.write(f"**Dataset Loaded:** {df.shape[0]} rows")
        
        if st.checkbox("Show Debug Comparison"):
            st.write("**Columns in CSV:**", list(df.columns))
            st.write("**Model Expected:**", ALL_FEATURES)

        if st.button("🚀 Run Prediction Pipeline"):
            # 1. Preprocess (No Scaling)
            X_clean = preprocess_pipeline(df)
            
            if X_clean is None:
                st.error("No valid data remaining for prediction.")
            else:
                # 2. Predict directly on raw features
                predictions = model.predict(X_clean)
                
                # 3. Align Results
                result_df = df.loc[X_clean.index].copy()
                result_df["Predicted_PN_RM"] = predictions
                
                st.success("Predictions Generated Successfully")
                
                # 4. Evaluation Mode
                if TARGET_COL in result_df.columns:
                    st.divider()
                    st.header("📊 Evaluation Mode")
                    
                    y_real = result_df[TARGET_COL]
                    y_pred = result_df["Predicted_PN_RM"]
                    
                    # Metrics
                    mae = mean_absolute_error(y_real, y_pred)
                    rmse = np.sqrt(mean_squared_error(y_real, y_pred))
                    r2 = r2_score(y_real, y_pred)
                    
                    m1, m2, m3 = st.columns(3)
                    m1.metric("MAE", f"{mae:.4f}")
                    m2.metric("RMSE", f"{rmse:.4f}")
                    m3.metric("R² Score", f"{r2:.4f}")
                    
                    # Graphs
                    st.subheader("Visual Analysis")
                    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6))
                    ax1.plot(y_real.values, label="Real", color="blue", alpha=0.7)
                    ax1.plot(y_pred.values, label="Predicted", color="red", linestyle="--")
                    ax1.set_title("Real vs Predicted")
                    ax1.legend()
                    ax2.hist(y_real - y_pred, bins=30, color="orange", alpha=0.7)
                    ax2.set_title("Error Distribution")
                    st.pyplot(fig)
                
                # Table
                st.dataframe(result_df, use_container_width=True)
                
                csv_data = result_df.to_csv(index=False).encode('utf-8')
                st.download_button("📥 Download Predictions", csv_data, "predictions.csv", "text/csv")
