# Ferroelectric R2 & Electrostriction Analysis Tool (`R2_Tool`)

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![GUI](https://img.shields.io/badge/GUI-PySide6%20(Qt6)-41CD52)](https://doc.qt.io/qtforpython-6/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

## Windows x64 免安装版

在 [Releases](https://github.com/ZhiJieH-mat/R2_Tool/releases) 中选择对应版本的 `R2_Tool.exe`。将文件保存到可写目录后双击，无需安装 Python。首次启动需要解压运行库，请稍候。

- 记录和设置位于 EXE 旁的 `R2_Tool_files/data/`。迁移时请先关闭程序，再复制整个 `R2_Tool_files` 文件夹。
- 发布包不含个人记录。合成 CSV 用于测试脚本。
- 在 Windows x64 上自行构建时，先按下文安装源码依赖，在同一虚拟环境执行 `python -m pip install pyinstaller==6.22.3`，再运行 `build_windows.bat`。生成文件位于 `dist/`。构建环境为 Python 3.13.7。


面向铁电/电活性聚合物薄膜（如 PVDF 体系）的桌面端分析工具，用于 **交流漏电导电扣除敏感性分析（$R_2$ 情景扫描）**、**$P\text{–}E$ 电滞回线关键参数提取（$P_r, E_c, \int E\,\mathrm{d}P$）** 以及 **电位移/极化域电致伸缩系数 $Q$ 拟合与诊断**。

A desktop PySide6 application for ferroelectric / electroactive polymer film analysis, supporting **AC conduction leakage subtraction sensitivity ($R_2$ scenario sweep)**, **$P\text{–}E$ hysteresis loop metrics ($P_r, E_c, \int E\,\mathrm{d}P$)**, and **electrostriction coefficient ($Q$) fitting & diagnostics**.

---

## v1.1.0 · TFZ 导入与 Q₃₃ 分析

[下载 Windows x64 免安装版](https://github.com/ZhiJieH-mat/R2_Tool/releases/download/v1.1.0/R2_Tool.exe) · [发布说明与 SHA256 校验值](https://github.com/ZhiJieH-mat/R2_Tool/releases/tag/v1.1.0)

拖入 aixPlorer 的 `.tfz` 文件或点击「导入 DAT / TFZ」。目前支持 AIX-TFA Piezo 模块的 **13 列 PZM 单回线**。其他结构请先用仪器软件导出 DAT。程序按表读取时间、电压、电流、极化和位移，并保留仪器状态。若可见记录少于导入数量，点击「显示全部记录」检查零幅值、状态和通道筛选。显示隐藏记录不会修正仪器异常。

原 Q 拟合弹窗已并入「Q₃₃ 电致伸缩分析」。

| 页面 | 用途 |
| --- | --- |
| 单样品拟合 | 查看高场支路、全回线和扣除前后结果 |
| 模型对比与验证 | 比较 Liu、Katsouras 模型与实验结果，通过「显示验证判据」独立设置阈值 |
| 多样品联合回归 | 勾选参与记录，查看共享系数、置信区间和分圈残差。已勾选但被筛选隐藏的记录仍参与计算 |

**English** — Import 13-column aixPlorer PZM single-loop TFZ files. Use DAT for other layouts. The integrated Q₃₃ workspace provides single-sample fitting, model validation with independent thresholds, and multi-sample regression.

## 核心功能 / Key Features

- **多格式数据拖放导入 (`r2core.py`, `r2gui.py`)**
  - 直接拖入铁电分析仪（如 aixACCT TFA3000 / aixPlorer）导出的 `.dat` 原始波形文件，或手动录入/粘贴电压 $V$、极化强度 $P$、位移 $D$ 数据及厚度、频率、电极面积。
  - 支持批量管理多条测量记录，勾选项控制参与对比与联合拟合的记录。
- **交流导电扣除敏感性（$R_2$ 情景分析）**
  - 按 $P_{\text{corr}} = P_1 - \frac{1}{A R_2}\int V\,\mathrm{d}t$ 实时扣除不同假设漏电电阻 $R_2\ (\text{G}\Omega)$ 的导电积分贡献，支持预设挡位与自定义任意 $R_2$ 值。
  - 双视图对比：左图整圈 $P\text{–}E$ 回线、右图近零电场放大图，自动提示路径积分或零场开口反号（过扣预警）。
- **三种极化参考模式与电致伸缩 $Q$ 拟合**
  - **低场增量模式 (`low_inc`)**：保留仪器 $P_1$ 增量基准；
  - **低场绝对极化模式 (`low_abs`)**：结合手动输入初态极化 $P_0$ 执行 $P_0$ 约束 $Q$ 拟合；
  - **高场双极模式 (`bipolar`)**：极值居中，支持高 $P^2$ 四支路可逆拟合与 $|E|$ 区间离峰表观斜率提取，并可切换原始位移 / 首尾线性去漂移 / 整圈统一漂移项。
- **数据安全与导出**
  - 临时文件写入 + `fsync` + 原子替换自动保存，支持将原始与处理后逐点数据及汇总结果导出为 Excel（`.xlsx`）和 CSV。

---

## 快速安装与运行 / Installation & Usage

```bash
# 1. 克隆仓库 / Clone the repository
git clone https://github.com/ZhiJieH-mat/R2_Tool.git
cd R2_Tool

# 2. 创建并激活虚拟环境 / Create & activate a virtual environment
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 3. 安装依赖 / Install dependencies
pip install -r requirements.txt

# 4. 启动软件 / Launch the GUI
python r2gui.py
```

Windows 用户配置好 `.venv` 后，也可直接双击 `启动R2分析工具.bat` 启动。

---

## 示例数据与算法验证 / Examples & Verification

仓库内置了纯数学合成的铁电 $P\text{–}E$ 与电致伸缩波形示例（`examples/synthetic_pe_loop.csv`，含已知真值漏电电阻 $R_2 = 1.0\ \text{G}\Omega$ 与电致伸缩系数 $Q = -2.5\ \text{m}^4/\text{C}^2$）以及自动验证脚本（`tests/test_r2core.py`）：

```bash
python tests/test_r2core.py
```

---

## 科研方法说明与免责声明 / Scientific Methodology & Disclaimer

- 本软件用于铁电薄膜的交流导电扣除敏感性分析与电致伸缩系数 $Q$ 评估。$R_2$ 扣除模型假设漏电电流符合欧姆定律 $I_{\text{leak}} = V / R_2$，其适用性受非线性漏电、空间电荷注入、测试频率及位移漂移等因素影响。
- 软件输出的过扣预警、支路可逆性判定与评级仅供参考，正式发表前请结合不同频率测试、直流漏电流测试（$I\text{–}V$）或独立应变测量结果进行交叉验证。
- 作者不对基于本软件结果得出的科研结论承担法律责任。

---

## 参考文献 / References

以下文献为理解 PVDF 及其共聚物的极化、压电响应与电致伸缩提供背景。软件中的 $R_2$ 扫描采用上文的欧姆漏电假设。引用具体的扣除公式、拟合窗口或判据时，请分别核对其推导和适用条件。

1. Huang, Y., Rui, G., et al. (2021). [Enhanced piezoelectricity from highly polarizable oriented amorphous fractions in biaxially oriented poly(vinylidene fluoride) with pure β crystals](https://doi.org/10.1038/s41467-020-20662-7). *Nature Communications*, **12**, 675.
2. Liu, Y., et al. (2018). [Ferroelectric polymers exhibiting behaviour reminiscent of a morphotropic phase boundary](https://doi.org/10.1038/s41586-018-0550-z). *Nature*, **562**, 96–100.
3. Katsouras, I., et al. (2016). [The negative piezoelectric effect of the ferroelectric polymer poly(vinylidene fluoride)](https://doi.org/10.1038/nmat4423). *Nature Materials*, **15**, 78–84.

## 作者说明与反馈 / About & Feedback

我是 2025 级研究生，预计于 2028 年毕业。我在 GPT 和 Gemini 的帮助下完成了这个项目。

如果你对项目有任何建议，欢迎发邮件至 [2512671668@qq.com](mailto:2512671668@qq.com)。在我毕业前，只要相关 AI 服务的订阅仍然有效，我就会根据大家的建议持续改进这个项目。

## 作者与许可协议 / Author & License

- **作者 / Author**: HSIAO ([@ZhiJieH-mat](https://github.com/ZhiJieH-mat)) · ORCID: [0009-0009-6017-0128](https://orcid.org/0009-0009-6017-0128)
- **许可协议 / License**: 本项目采用 [GNU General Public License v3.0 (GPL-3.0)](LICENSE) 开源（与 `PySide6` 的 LGPL-3.0 / GPL-3.0 许可兼容）。
- **引用 / Citation**: 如本软件对您的研究有所帮助，请点击 GitHub 右侧栏 **Cite this repository** 或参考 [`CITATION.cff`](CITATION.cff)。
