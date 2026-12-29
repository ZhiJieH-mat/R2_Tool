import sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ui.main_window import MainWindow
from ui.publication import *
from io_layer.parsers import load_any_file
from openpyxl import load_workbook
def run(tmp,src):
    w=MainWindow(data_dir=tmp,export_dir=tmp)
    for key in ("LM.dat","CVM.dat","YDPU.dat","XUNDP.dat","High.csv"):
        assert w.import_file_direct(src/("Sample88-"+key))
    w.pzm_ws.r2_input.setValue(15)
    w.val_ws.notes_edit.setText("模拟")
    for k,uid in w.tree_panel._item_map:
        d=getattr(w.store,k.lower())[uid]
        out,dat=record(w,k,d)
        print(k,d.name,len(out))
        for ext in ("xlsx","csv","dat"):
            path=tmp/("sample."+ext)
            write(path,out,conditions(w,d),dat)
        if k=="CVM":
            assert out["d33"][0]==out.summary["d33_avg"][0]=="pm/V"
            np.testing.assert_allclose(out["d33"][1],np.array(d.bias_rows)[:,3]*1e12)
        if k=="LM":assert {"R_dc","n","RMSE_Ohm","RMSE_Power"}<=set(out.summary)
        parsed=getattr(load_any_file(path),k.lower())
        assert len(parsed)==1
        if k=="PZM":np.testing.assert_allclose(parsed[0].d_cm2,d.d_cm2)
        if k=="PM":assert parsed[0].sequence==d.sequence
        if k=="LM":np.testing.assert_allclose(parsed[0].j_med_am2,d.j_med_am2)
        if k=="CVM":np.testing.assert_allclose(parsed[0].bias_rows,d.bias_rows)
    v=w.val_ws
    w.tabs.setCurrentIndex(4)
    assert not hasattr(v,"mode") and not hasattr(v,"load_pool_btn")
    assert len(v.rows)==6 and len(v.plot.figure.axes[0].patches)==6
    assert all(r[3] is None for r in v.rows[:3]) and v.rows[3][3] is not None
    original=np.array([row[1] for row in v.rows[:4]])
    prediction=v.rows[2][4]
    v.p0_spin.setValue(v.p0_spin.value()*2)
    v.flush_inputs()
    np.testing.assert_allclose(original,[row[1] for row in v.rows[:4]])
    np.testing.assert_allclose(v.rows[2][4],prediction*2)
    w.store.get_recipe(w._active_pzm_uid).excluded_indices=[3,8]
    points,note=current(w)
    assert "Kat_pure_Q_m4_c2" in points.summary
    assert not points["Kat_in_fit"][1][3]
    assert points.summary["Katsouras参拟点数"][1][0]==len(points["t"][1])-2
    np.testing.assert_allclose(points.summary["Q_k"][1][0],v.rows[3][1])
    np.testing.assert_allclose(points.summary["d_c"][1][0],v.rows[3][3])
    assert len(points.curves["Liu_raw_pos_D2"][1])==101
    assert points.summary["harm_u1"][0]=="nm"
    w.tabs.setCurrentIndex(2)
    w.pm_tabs.setCurrentIndex(1)
    w.kin.path=str(src/"Sample88-K.csv")
    w.kin.reload()
    w.kin.auto()
    out,note=current(w)
    write(tmp/"kin.xlsx",out,note)
    write(tmp/"kin.csv",out,note)
    book=load_workbook(tmp/"kin.xlsx")
    assert book.sheetnames==["实验与逐点数据","拟合曲线数据","汇总参数与判定"]
    assert book.worksheets[0].max_row==3+len(w.kin.rows)
    assert book.worksheets[1].max_row==163
    assert len(list(csv.reader((tmp/"kin.csv").open(encoding="utf-8-sig"))))==3+len(w.kin.rows)
    assert "来源文件" in out.summary and "Merz_Ea_MVm" in out.summary
    assert not any("_child" in str(c.value) for sh in book for c in sh[1])
    w.tabs.setCurrentIndex(4)
    v.export_excel_report(tmp/"check.xlsx")
    print(load_workbook(tmp/"check.xlsx").sheetnames)
    book=load_workbook(tmp/"check.xlsx")
    assert {"PM_汇总","LM_导电拟合","CVM_摘要","动力学_KAI_Merz"}<=set(book.sheetnames)
    assert book["Katsouras逐点与残差"]["J5"].value=="否"
    np.testing.assert_allclose(book["模型预测对照"]["W5"].value,points.summary["Q_k"][1][0])
    np.testing.assert_allclose(book["模型预测对照"]["Z5"].value,points.summary["d_c"][1][0])
    fig=w.pzm_ws.plot.figure
    assert len(fig.axes)==4
    for ext,idx in zip(("svg","pdf","png","tiff"),(-1,0,1,2)):
        render(fig,tmp/("test."+ext),idx,idx==0)
    for page in ("峰值","敏感性","扫描","Liu"):
        w.tabs.setCurrentIndex(0 if page in ("峰值","敏感性") else 1)
        w.tabs.currentWidget().setCurrentWidget(w.pages[page])
        print(page,len(current(w)[0]))
    old=w.snapshot()
    old.update(mode=4,model_kind="手动")
    initial=old["val"].copy()
    old["val"][2:2]=[99,88]
    w.restore(old)
    assert w.snapshot()["val"]==initial
    assert len(v.rows)==6 and v.rows[2][1]!=99
    w.tabs.setCurrentIndex(4)
    assert w.import_file_direct(src/"Sample88-LowA.csv")
    w.tabs.setCurrentIndex(4)
    assert "LowA" in v.origins.text()
    assert v.p0_spin.value()==initial[0] and v.eps_spin.value()==initial[1]
    w._active_pzm_uid=None
    v._apply_inputs_and_redraw()
    assert len(v.plot.figure.axes[0].patches)==2 and not any(row[4] is not None for row in v.rows[:4])
    print("PASS")
if __name__=="__main__":
    app=W.QApplication([])
    with tempfile.TemporaryDirectory() as tmp:run(Path(tmp),Path(sys.argv[1]))

