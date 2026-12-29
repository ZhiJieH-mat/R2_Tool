# 铁电压电解耦分析工作台 / Ferroelectric-Piezoelectric Decoupling Workbench (`R2_Tool` v2.0)

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![GUI](https://img.shields.io/badge/GUI-PySide6%20(Qt6)-41CD52)](https://doc.qt.io/qtforpython-6/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[♥ 支持作者 / Support HSIAO](.github/sponsor.md)

面向铁电/压电聚合物薄膜（如 β-PVDF 及其共聚物）的桌面端科研分析工作台。内部强制采用严格 SI 单位制，提供 **PZM 电滞与应变诊断（含三回线自动分拆与 $R_2$ 动态漏电扣除前后对比）**、**Liu 高场可逆区 / Katsouras 全圈 / 400 点同步谐波 / 多圈共享电致伸缩分析**、**PM 脉冲极化（`-YDPU--` / `XUNDP`）与翻转动力学（非线性 KAI / Wang 线性化 / NLS 洛伦兹 / Merz 激活场）**、**LM 直流导电机制与 CVM 介电偏置分析**，以及 **跨模块 $d_{33}$ 联合验证、Origin 三表导出与 600 dpi SCI 期刊出图**。

A desktop PySide6 research workbench for ferroelectric / piezoelectric polymer films (e.g., PVDF-based polymers), built on a strict SI internal architecture. It integrates PZM hysteresis & strain diagnostics (including three-loop `P1/P2/P3` auto-splitting and `R₂` leakage before/after comparison), electrostriction (`Liu` high-field reversible branches, `Katsouras` full-loop, 400-pt synchronous DFT harmonics, multi-loop shared regression), PM pulse polarization (`-YDPU--` / `XUNDP`) & switching kinetics (`KAI` / `Wang` / `NLS` / `Merz`), LM DC conduction & CVM dielectric bias analysis, cross-module `d₃₃` validation, Origin 3-sheet export, and 600 dpi SCI publication figure export.

---

## 使用说明书与脱敏示例 / User Manual & Synthetic Examples

- **24 页完整使用说明书（PDF，推荐直接在线阅读）**：[`docs/铁电压电解耦分析工作台-使用说明书.pdf`](docs/%E9%93%81%E7%94%B5%E5%8E%8B%E7%94%B5%E8%A7%A3%E8%80%A6%E5%88%86%E6%9E%90%E5%B7%A5%E4%BD%9C%E5%8F%B0-%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E%E4%B9%A6.pdf)
- **可编辑 Word 版说明书**：[`docs/铁电压电解耦分析工作台-使用说明书.docx`](docs/%E9%93%81%E7%94%B5%E5%8E%8B%E7%94%B5%E8%A7%A3%E8%80%A6%E5%88%86%E6%9E%90%E5%B7%A5%E4%BD%9C%E5%8F%B0-%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E%E4%B9%A6.docx)
- **独立代码合成教学算例 `Sample88`（零真实实验数据）**：[`examples/Sample88/`](examples/Sample88/)（含 [`generate.py`](examples/Sample88/generate.py)、9 份合成数据、可重开项目 `Sample88.r2proj.json`、Origin 导出示例及 15 表综合报告）
- **标准 `.dat` 复制粘贴导入模板**：[`templates/`](templates/)（支持从 Excel / Origin 直接粘贴并拖入导入，软件内亦可按 `Ctrl+T` 导出）
- **经典单圈合成波形**：[`examples/synthetic_pe_loop.csv`](examples/synthetic_pe_loop.csv)

---

## v2.0 架构与核心功能 / Architecture & Key Features

### 四层解耦架构（严格 SI 内核）

- **`io_layer/`（数据适配与单位层，零 UI 依赖）**：统一解析 aixPlorer 二进制（`.tfz/.tfp/.tfl/.tfc`）、ASCII `.dat`（含 `#` 注释与 Tab/逗号兼容）、单圈/动力学 `.csv`，并强制换算为严格 SI 单位（`m, m², s, V, V/m, A, A/m², C/m², Ω, 1, m⁴/C², m/V, J/m³`）。
- **`core/`（物理模型与算法层，零 UI 依赖）**：漏电梯形积分补偿（含三回线拼接 `P1` 保护）、应变去漂移、掩码最小二乘与剖分缩放网格非线性求解器、电致伸缩/谐波、翻转动力学与直流导电模型、红黄绿状态诊断。
- **`state/`（状态与可移植项目层，零 UI 依赖）**：只读 SI 数据集、非破坏性剔点掩码（`excluded_indices`）、轮次标签、带时间戳的处理历史（`Ctrl+H`）与原子写入 `.r2proj.json` 项目归档。
- **`ui/`（五大专责工作区）**：
  1. **PZM 电滞与应变**：60 fps 滑块与手输 $R_2$（有限 $R_2$ 时自动叠加扣除前后对比与 $V/R_2$ 漏电流）、二维矩形框选拟合/剔除/恢复与单点切换、电流峰与矫顽场诊断、14 档 $R_2$ 敏感性扫描（支持仅缩放有效区间）。三回线自动拆分为 `P1 拼接闭合`、`P2-Pulse1 (V+)`、`P3-Pulse3 (V-)` 三个子分支并对 `P1` 启用保护。
  2. **电致伸缩与谐波**：Katsouras 全圈回归（$S = S_0 + Q_K D^2 + d_c |E| \tanh(D/D^*)$）与 400 点同步 DFT 谐波、Liu 高场可逆区正负侧单调搜索与四行模型对照、50%–90% 窗口扫描（164 行）、多圈共享参数与 $P_0$ 约束联合回归。
  3. **PM 与翻转动力学**：`XUNDP` 成对脉冲背景扣除、`-YDPU--` 四脉冲初态极化 $P_0$ 读出；非线性 KAI、Wang 线性化 KAI、NLS 洛伦兹分布与 Merz 激活场回归（含 TFP 脉冲平台提取与前沿占比 $>50\%$ 预警）。
  4. **LM 漏电与 CVM 介电**：分支拆分（至峰值/峰值后）、中位电流密度拟合选项、过原点欧姆 $R_{\mathrm{dc}}$ / 幂律 / Poole–Frenkel 诊断（直流 $R_{\mathrm{dc}}$ 仅作参考，绝不覆写动态 $R_2$）；CVM 摘要与偏置表（`pm/V` 统一展示）。
  5. **跨模块联合验证与透明导出**：显式输入 $P_0$、$\varepsilon_r$ 与实测对照 $d_{33}$，自动计算四模型预测并与实测并列六柱对照；支持顶部 **导出 Origin 绘图数据**（3 表分离 3 行表头 `.xlsx` / `.csv`）、树右键单条/批量导出（含无损可重导 `.dat`）、**导出完整分析报告**（最多 15 表 `.xlsx`）、**SCI 导出**（中英文 85/170 mm、600 dpi `SVG/PDF/PNG/TIFF`）及轻量 **处理溯源 JSON**。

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

Windows 用户配置好 `.venv` 后，可直接双击 `启动铁电压电解耦分析工作台.bat`（或兼容脚本 `启动R2分析工具.bat`）启动。

### Windows x64 免安装版 / Standalone Windows Build

- **直接下载运行**：在 [Releases (v2.0.0)](https://github.com/ZhiJieH-mat/R2_Tool/releases/tag/v2.0.0) 中下载 `R2_Tool.exe` 至任意可写文件夹后双击即可运行，无需安装 Python。
- **数据与配置目录**：免安装版运行时的设置与导出默认保存在 `EXE` 同级的 `R2_Tool_files/`（`data/`、`exports/`、`templates/`）中；升级或迁移前请先关闭程序并备份 `R2_Tool_files` 文件夹。
- **自行打包构建**：在 Windows x64 虚拟环境中执行 `python -m pip install pyinstaller` 后运行 `build_windows.bat`，生成文件位于 `dist/R2_Tool.exe`。

---

## 自动回归测试（纯合成数据）/ Automated Verification

全部测试脚本仅使用仓库内置的纯合成示例（`examples/synthetic_pe_loop.csv` 与 `examples/Sample88/`），无需任何外部实验文件，均在隔离临时目录与离屏 Qt 模式下运行：

```powershell
$env:QT_QPA_PLATFORM='offscreen'
python tests/test_r2core.py
python tests/test_architecture_and_full.py
python tests/test_controls.py
python tests/test_rectangle.py
python tests/test_restore.py
python tests/test_upgrade.py examples/Sample88
```

---

## 科研方法说明与免责声明 / Scientific Methodology & Disclaimer

- 本软件用于铁电/压电薄膜的交流导电扣除敏感性分析、电致伸缩系数 $Q_{33}$ 提取、脉冲翻转动力学拟合与跨模块压电验证。$R_2$ 扣除模型假设漏电电流符合欧姆定律 $I_{\text{leak}} = V / R_2$，其适用性受非线性漏电、空间电荷注入、测试频率及位移漂移等因素影响。
- 软件输出的过扣预警、支路可逆性工程判据与分级仅供参考，正式发表前请结合不同频率测试、直流漏电流测试（$I\text{–}V$）或独立压电/应变测量结果进行交叉验证，并在论文中区分原文献公式与软件数值实现细节。
- 作者不对基于本软件结果得出的科研结论承担法律责任。

---

## 参考文献 / References

1. Liu, Y. et al. (2018). [Ferroelectric polymers exhibiting behaviour reminiscent of a morphotropic phase boundary](https://doi.org/10.1038/s41586-018-0550-z). *Nature*, **562**, 96–100.
2. Katsouras, I. et al. (2016). [The negative piezoelectric effect of the ferroelectric polymer poly(vinylidene fluoride)](https://doi.org/10.1038/nmat4423). *Nature Materials*, **15**, 78–84.
3. Ishibashi, Y. & Takagi, Y. (1971). [Note on Ferroelectric Domain Switching](https://doi.org/10.1143/JPSJ.31.506). *J. Phys. Soc. Jpn.*, **31**, 506–510.
4. Hu, W. J. et al. (2014). [Universal Ferroelectric Switching Dynamics of Vinylidene Fluoride-trifluoroethylene Copolymer Films](https://doi.org/10.1038/srep04772). *Scientific Reports*, **4**, 4772.
5. Wang, Y. et al. (2025). [Intrinsic ferroelectric elastomers with ultrahigh Curie temperature and fast polarization switching](https://doi.org/10.1038/s41467-025-64263-8). *Nature Communications*, **16**, 9219.
6. Jo, J. Y. et al. (2007). [Domain Switching Kinetics in Disordered Ferroelectric Thin Films](https://doi.org/10.1103/PhysRevLett.99.267602). *Phys. Rev. Lett.*, **99**, 267602.
7. Merz, W. J. (1954). [Domain Formation and Domain Wall Motions in Ferroelectric BaTiO3 Single Crystals](https://doi.org/10.1103/PhysRev.95.690). *Phys. Rev.*, **95**, 690–698.
8. Segatto, M. et al. (2022). [Limitations to Electrical Probing of Spontaneous Polarization in Ferroelectric-Dielectric Heterostructures](https://doi.org/10.1109/JEDS.2022.3164652). *IEEE J. Electron Devices Soc.*, **10**, 322–329.
9. Chiu, F.-C. (2014). [A Review on Conduction Mechanisms in Dielectric Films](https://doi.org/10.1155/2014/578168). *Adv. Mater. Sci. Eng.*, **2014**, 578168.
10. Huang, Y., Rui, G., et al. (2021). [Enhanced piezoelectricity from highly polarizable oriented amorphous fractions in biaxially oriented poly(vinylidene fluoride) with pure β crystals](https://doi.org/10.1038/s41467-020-20662-7). *Nature Communications*, **12**, 675.

## 作者说明与反馈 / About & Feedback

我是 2025 级研究生，预计于 2028 年毕业。我在 GPT 和 Gemini 的帮助下完成了这个项目。

如果你对项目有任何建议，欢迎发邮件至 [2512671668@qq.com](mailto:2512671668@qq.com)。在我毕业前，只要相关 AI 服务的订阅仍然有效，我就会根据大家的建议持续改进这个项目。

## 支持项目 / Support R2 Tool

如果 R2 Tool 帮到了你的研究，欢迎给项目点亮 Star、引用软件，或通过微信支持后续维护。**赞赏自愿，金额自定，所有功能免费。**

If R2 Tool helps your research, consider starring or citing it. Optional WeChat contributions of any amount help maintain the software. All features remain free.

<details>
<summary>查看 HSIAO 微信赞赏码 / Show WeChat appreciation code</summary>

<img src=".github/assets/wechat-support.jpg" alt="HSIAO 微信赞赏码 / WeChat appreciation code" width="320">

[打开赞赏页 / Open support page](.github/sponsor.md)

</details>

## 作者与许可协议 / Author & License

- **作者 / Author**: HSIAO ([@ZhiJieH-mat](https://github.com/ZhiJieH-mat)) · ORCID: [0009-0009-6017-0128](https://orcid.org/0009-0009-6017-0128)
- **许可协议 / License**: 本项目采用 [GNU General Public License v3.0 (GPL-3.0)](LICENSE) 开源（与 `PySide6` 的 LGPL-3.0 / GPL-3.0 许可兼容）。
- **引用 / Citation**: 如本软件对您的研究有所帮助，请点击 GitHub 右侧栏 **Cite this repository** 或参考 [`CITATION.cff`](CITATION.cff)。
