import os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import numpy as np
from ui.main_window import MainWindow
from io_layer.parsers import load_any_file
from PySide6.QtWidgets import QApplication
from r2kinetics import _edge_note

def check(tfc,dat):
    assert _edge_note(.01,.001)=="" and "前沿占比 60.0%" in _edge_note(.01,.006)
    a,b=load_any_file(tfc),load_any_file(dat)
    assert a.kind==b.kind=="CVM" and len(a.cvm)==len(b.cvm)>0
    for x,y in zip(a.cvm,b.cvm):
        assert x.name==y.name and x.status==y.status
        np.testing.assert_allclose([x.eps_r,x.d33_av_mv,x.tan_d_av],[y.eps_r,y.d33_av_mv,y.tan_d_av],rtol=1e-5,atol=0)
        np.testing.assert_allclose(x.bias_rows,y.bias_rows,rtol=1e-5,atol=0)
    print("PASS CVM tables",len(a.cvm),"bias rows",sum(len(x.bias_rows) for x in a.cvm))
    app=QApplication([])
    with tempfile.TemporaryDirectory() as d:
        w=MainWindow(data_dir=Path(d),export_dir=Path(d))
        w.show()
        assert w.import_file_direct(tfc)==len(a.cvm)
        app.processEvents()
        assert w.tabs.currentIndex()==w.TAB_LM and w.lm_tabs.currentIndex()==1
        assert len(w.pages["CVM"].data)==len(a.cvm[0].bias_rows)
        assert not hasattr(w.pages["CVM"],"publish")
        w.close()
        print("PASS native import, CVM view")
if __name__=="__main__":check(*sys.argv[1:])
