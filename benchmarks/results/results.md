# Measured results

ProofKiwi 0.7.0 · Z3 4.16.0 · Python 3.12.16 · OS macOS-26.5.1-arm64-arm-64bit · Arch arm64

## Controlled pairs

| Method | TP | TN | FP | FN | Inconclusive | Median ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| text | 60 | 0 | 40 | 0 | 0 | 0.000375 | 0.000542 |
| recheck | 20 | 40 | 0 | 40 | 0 | 2.875687 | 3.391916 |
| diff | 60 | 36 | 4 | 0 | 0 | 26.143250 | 28.935542 |

## Cases requiring investigation

- text · FP · `safe-00`, `safe-01`, `safe-02`, `safe-03`, `safe-04`, `safe-05`, `safe-06`, `safe-07`, `safe-08`, `safe-09`, `safe-10`, `safe-11`, `safe-12`, `safe-13`, `safe-14`, `safe-15`, `safe-16`, `safe-17`, `safe-18`, `safe-19`, `equivalent-00`, `equivalent-01`, `equivalent-02`, `equivalent-03`, `equivalent-04`, `equivalent-05`, `equivalent-06`, `equivalent-07`, `equivalent-08`, `equivalent-09`, `equivalent-10`, `equivalent-11`, `equivalent-12`, `equivalent-13`, `equivalent-14`, `equivalent-15`, `equivalent-16`, `equivalent-17`, `equivalent-18`, `equivalent-19`
- recheck · FN · `loss-00`, `loss-01`, `loss-02`, `loss-03`, `loss-04`, `loss-05`, `loss-06`, `loss-07`, `loss-08`, `loss-09`, `loss-10`, `loss-11`, `loss-12`, `loss-13`, `loss-14`, `loss-15`, `loss-16`, `loss-17`, `loss-18`, `loss-19`, `premise-00`, `premise-01`, `premise-02`, `premise-03`, `premise-04`, `premise-05`, `premise-06`, `premise-07`, `premise-08`, `premise-09`, `premise-10`, `premise-11`, `premise-12`, `premise-13`, `premise-14`, `premise-15`, `premise-16`, `premise-17`, `premise-18`, `premise-19`
- diff · FP · `safe-04`, `safe-09`, `safe-14`, `safe-19`

## Executed upstream decisions

| Project | Revision | Matched | Refuted | Other |
|---|---|---:|---:|---:|
| cachetools | [4d11ef92](https://github.com/tkem/cachetools/tree/4d11ef92d57e9d838e9160cb5c023baff099c60a) | 460 | 0 | 0 |
| cachetools | [91aa4c63](https://github.com/tkem/cachetools/tree/91aa4c63f5716d8717ee2f898a01f40ce26986ae) | 460 | 0 | 0 |
| httpx | [ff9813e8](https://github.com/encode/httpx/tree/ff9813e84dab56f0f3c4ef3a159a4cce8c644a91) | 1000 | 0 | 0 |
| httpx | [a761e17a](https://github.com/encode/httpx/tree/a761e17abc9649d62dd1ff4c9df975c5ed1c6f99) | 1000 | 0 | 0 |
| qinzora | [8dab1500](https://github.com/vinidutraa/qinzora/tree/8dab15003a180089a4b79f12c37e488a30c70f08) | 480 | 0 | 0 |

cachetools changed decisions on 20 of 460 inputs.

httpx changed decisions on 195 of 1000 inputs.

See the [protocol and limitations](../README.md).
