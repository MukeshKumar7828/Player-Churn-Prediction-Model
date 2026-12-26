# Model interface

Each module in `churn.models` (`constant`, `rule`, `logistic`, `gbm`, `mlp`) exposes:

    fit(train_df, val_df, config, seed) -> Fitted

`Fitted` has `score(df) -> ndarray`, `predict_proba(df) -> ndarray` (calibrated, churn
probability) and `info: dict` (settings for the train report).

Rules:
- frames come only from `load_partitions`; features are `partitions.columns`, in that order
- `fit` never receives test or held-out rows
- scaling is fitted on `train_df`
- same inputs and seed give the same output (`mlp`: within 0.001)
