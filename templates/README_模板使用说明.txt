铁电压电解耦分析工作台 标准 .dat 导入模板使用说明
========================================

本目录包含 4 份开箱即可导入铁电压电解耦分析工作台的标准 .dat 模板（内含合成示例数据）：
  1. template_PZM_single.dat  —— 单圈电滞与应变（PZM）
  2. template_PM_YDPU.dat     —— 脉冲极化（PM，默认 YDPU，可改为 XUNDP）
  3. template_LM.dat          —— 直流漏电流（LM）
  4. template_CVM.dat         —— 介电与小信号压电（CVM）

使用步骤（从 Excel / Origin / 其他仪器软件复制粘贴）：
  1. 复制对应模板文件并重命名（如 02-PZM.dat）。
  2. 用记事本或 VS Code 打开，修改表头中的 SampleName、Thickness [nm]、Area [mm2] 等参数。
     注意：Thickness 单位是 nm（例如 8 μm 填 8000，10 μm 填 10000）。
  3. 保留 TfaModule 行和列名行，将其他软件的数据列直接复制粘贴替换下方数字行。
     数据行同时支持 Tab（Excel 默认复制）和英文逗号分隔，以 # 开头的说明行会自动忽略。
  4. 保存后直接拖入铁电压电解耦分析工作台窗口或点击“导入数据”，软件会自动识别对应模块并换算为 SI 单位。
