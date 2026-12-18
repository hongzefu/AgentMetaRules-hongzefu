# 各机器硬件与下载落点

2026-12-17（美东）记录。这是带日期的实测记录，不是判据门槛；硬件或网络变化时以当场实测为准，按第 0 条记录差异。

## 约定：大文件下载放到 sled-vail

**sled-aspen 网口只有 100 Mb/s（实测下载约 11 MB/s），大文件下载（数据集、模型权重、HF 仓库、镜像等）一律放到 sled-vail（1000 Mb/s）上做**，需要时再从 vail 传到目标机。小文件（代码、依赖锁、几十 MB 以内）不受此限。

## 硬件一览

| 机器 | 网口 | GPU | CPU | 内存 | `/data` 剩余 | 来源 |
|---|---|---|---|---|---|---|
| sled-aspen（本仓正本所在，各项目环境 A） | `enp100s0` **100 Mb/s**，下载实测约 11 MB/s | 2 × RTX A6000 46 GB | AMD Threadripper PRO 5955WX，16 核 | 251 GB | 1.7 TB（14 T 盘已用 88%） | 本机实测 |
| sled-vail | `ens10f0` 1000 Mb/s | 2 × RTX 6000 Ada 46 GB | 32 核 | 377 GB | 2.7 TB | 2026-12-17 原会话实测，本会话未复核（主机密钥未核实） |
| sled-whistler | 未实测 | 未实测 | 未实测 | 未实测 | 未实测 | 主机密钥未经用户核实，未连接 |
| AWS p4de（环境 B） | 见 [machine-aws-p4de.md](machine-aws-p4de.md) | 8 × A100-SXM4-80GB | 96 vCPU | 1121 GiB | `/scratch` 6.9 T | 2026-10-13 实测，不 SSH |
| greatlakes | 未实测 | 按分区（如 spgpu A40） | — | — | — | 需 2FA，不探测（第 8 条） |
| MacBook | 未实测 | — | — | — | — | 不 SSH |

## 复测方法（只读）

```bash
for i in /sys/class/net/*/speed; do echo $i $(cat $i 2>/dev/null); done; nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; nproc; free -g; df -h /data
```

sled-vail、sled-whistler 首次 SSH 需用户核实主机密钥，不自行改 `known_hosts`。
