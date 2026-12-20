# Measured results

ProofKiwi 1.1.0 · Z3 4.16.0 · Python 3.12.16 · OS macOS-26.5.1-arm64-arm-64bit · Arch arm64

## Controlled pairs

| Method | TP | TN | FP | FN | Inconclusive | Median ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| text | 60 | 0 | 40 | 0 | 0 | 0.000646 | 0.000875 |
| recheck | 20 | 40 | 0 | 40 | 0 | 3.887708 | 4.846167 |
| diff | 60 | 40 | 0 | 0 | 0 | 35.593479 | 40.484083 |

## Cases requiring investigation

- text · FP · `safe-00`, `safe-01`, `safe-02`, `safe-03`, `safe-04`, `safe-05`, `safe-06`, `safe-07`, `safe-08`, `safe-09`, `safe-10`, `safe-11`, `safe-12`, `safe-13`, `safe-14`, `safe-15`, `safe-16`, `safe-17`, `safe-18`, `safe-19`, `equivalent-00`, `equivalent-01`, `equivalent-02`, `equivalent-03`, `equivalent-04`, `equivalent-05`, `equivalent-06`, `equivalent-07`, `equivalent-08`, `equivalent-09`, `equivalent-10`, `equivalent-11`, `equivalent-12`, `equivalent-13`, `equivalent-14`, `equivalent-15`, `equivalent-16`, `equivalent-17`, `equivalent-18`, `equivalent-19`
- recheck · FN · `loss-00`, `loss-01`, `loss-02`, `loss-03`, `loss-04`, `loss-05`, `loss-06`, `loss-07`, `loss-08`, `loss-09`, `loss-10`, `loss-11`, `loss-12`, `loss-13`, `loss-14`, `loss-15`, `loss-16`, `loss-17`, `loss-18`, `loss-19`, `premise-00`, `premise-01`, `premise-02`, `premise-03`, `premise-04`, `premise-05`, `premise-06`, `premise-07`, `premise-08`, `premise-09`, `premise-10`, `premise-11`, `premise-12`, `premise-13`, `premise-14`, `premise-15`, `premise-16`, `premise-17`, `premise-18`, `premise-19`

See the [protocol and limitations](../README.md).
