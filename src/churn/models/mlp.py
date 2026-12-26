"""Small neural network on the same features; CPU only and deterministic (research R2)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import average_precision_score
from sklearn.preprocessing import StandardScaler
from torch import nn

from .base import Fitted, calibrated, features


def _network(inputs: int, hidden: tuple[int, ...], dropout: float) -> nn.Sequential:
    layers: list[nn.Module] = []
    for width in hidden:
        layers += [nn.Linear(inputs, width), nn.ReLU(), nn.Dropout(dropout)]
        inputs = width
    layers.append(nn.Linear(inputs, 1))
    return nn.Sequential(*layers)


def fit(train_df: pd.DataFrame, val_df: pd.DataFrame, config: Any, seed: int) -> Fitted:
    m = config.models.mlp
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)
    scaler = StandardScaler().fit(features(train_df))

    def tensor(frame: pd.DataFrame) -> torch.Tensor:
        return torch.tensor(scaler.transform(features(frame)), dtype=torch.float32)

    x, x_val = tensor(train_df), tensor(val_df)
    y = torch.tensor(train_df["label"].to_numpy(), dtype=torch.float32)
    y_val = val_df["label"].to_numpy()
    positives = float(y.sum())
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor((len(y) - positives) / positives))
    net = _network(x.shape[1], m.hidden, m.dropout)
    optimiser = torch.optim.AdamW(net.parameters(), lr=m.learning_rate, weight_decay=m.weight_decay)
    order = torch.Generator().manual_seed(seed)

    def predict(inputs: torch.Tensor) -> np.ndarray:
        net.eval()
        with torch.no_grad():
            return torch.sigmoid(net(inputs).squeeze(1)).numpy().astype(float)

    best_ap, best_epoch, best_state = -1.0, 0, None
    for epoch in range(1, m.max_epochs + 1):
        net.train()
        for batch in torch.randperm(len(y), generator=order).split(m.batch_size):
            optimiser.zero_grad()
            loss_fn(net(x[batch]).squeeze(1), y[batch]).backward()
            optimiser.step()
        ap = average_precision_score(y_val, predict(x_val))
        if ap > best_ap:
            best_ap, best_epoch = ap, epoch
            best_state = {k: v.clone() for k, v in net.state_dict().items()}
        elif epoch - best_epoch >= m.patience:
            break
    net.load_state_dict(best_state)

    def score(frame: pd.DataFrame) -> np.ndarray:
        return predict(tensor(frame))

    info = {
        "best_epoch": best_epoch,
        "epochs_run": epoch,
        "best_validation_pr_auc": float(best_ap),
        "scaler_mean": [float(v) for v in scaler.mean_],
    }
    return calibrated(score, val_df, config, seed, info)
