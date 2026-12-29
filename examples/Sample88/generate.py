"""Numerical teaching fixtures. No external experimental input. Python 3 + numpy."""
import numpy as np
from pathlib import Path
p=Path(__file__).resolve().parent
def table(a):
    return '\n'.join('\t'.join(f'{v:.12g}' for v in row) for row in a)+'\n'
def dat(module,name,body):
    (p/f'Sample88-{name}.dat').write_text(f'TfaModule: {module}\nSampleName: Sample88-{name}\nThickness [nm]: 8000\nArea [mm2]: 7.069\nMeasurement Status: 0\n'+body,encoding='ascii')
A=7.069e-6
eps=8.8541878128e-12*16
Q=-2.4
t=np.linspace(0,.01,401)
x=2*np.pi*100*t
for k,F in [('High',130),('LowA',16),('LowB',27)]:
    e=F*np.sin(x)
    if k=='High':
        d=.056*np.tanh((e-40*np.sign(np.cos(x)))/10)+eps*1e6*e
    else:d=.056+eps*1e6*e
    v=e*8
    u=8000*Q*(d**2-.056**2)
    if k=="High":u+=0.55*np.cos(x)+0.20*np.sin(3*x)
    i=A*np.gradient(d,t)
    np.savetxt(p/f'Sample88-{k}.csv',np.c_[t,v,d*100,u,i],fmt='%.12g',delimiter=',',header='t_s,V,D_uCcm2,u_nm,I_A',comments='')
for seq in ('YDPU','XUNDP'):
    z=np.linspace(0,1,151)
    time=z*.001
    f=np.clip(np.minimum(z,1-z)*5,0,1)
    step=(1+np.tanh((z-.28)*14))/2
    step=(step-step[0])/(step[-1]-step[0])
    cols=[]
    for sym in seq:
        sign=1 if sym in 'UP' else -1
        amp=({'Y':-11.6,'P':12} if seq=='YDPU' else {'N':-11.2,'P':11.2}).get(sym,0)
        pol=sign*1.2*f+amp*step
        cols.extend([time,sign*800*f,A*np.gradient(pol*.01,time),pol])
    dat('PM',seq,'Pulse Sequence: '+seq+'\nPund Amplitude [V]: 800\n'+'\t'.join(['Time [s]\tV [V]\tI [A]\tP [uC/cm2]']*len(seq))+'\n'+table(np.column_stack(cols)))
e=np.r_[np.arange(0,101,5),np.arange(95,-1,-5)]
v=e*8
j=v/(80e9*A)*100
j[21:]+=.018*np.sin(np.pi*e[21:]/100)
dat('LM','LM','Voltage [V]\tLeakage Current Density [uA/cm2]\tMedian\tRange\tStatus\n'+table(np.c_[v,j,j,np.ones(len(j)),np.zeros(len(j))]))
b=np.linspace(-20,20,21)
dat('CVM','CVM','EpsAv [1]: 16\nTanDav [1]: 0.025\nd33av [nm/V]: -0.0375\nBias [V]\tC [F]\ttan(delta)\td33 [nm/V]\tphi33\n'+table(np.c_[b,eps*A/8e-6*(1+.02*np.cos(b/5)),.025+.002*np.sin(b/5),-.0375+.001*np.sin(b/7),178+np.sin(b/7)]))
rows=[]
for E in [60,75,90,105,120]:
    tau=.002*np.exp(520/E)
    for tm in np.geomspace(.008,100,19):
        rows.append([E,E,tm,11.2*(-np.expm1(-(tm/tau)**1.45))])
np.savetxt(p/'Sample88-K.csv',rows,delimiter=',',header='group,E_MVm,t_ms,Psw',fmt='%.12g',comments='')

# Synthetic three-loop PZM .dat (P1 spliced + P2 Pulse1 V+ + P3 Pulse3 V-)
e3=110*np.sin(x)
vp3=e3*8;vm3=-vp3
p2_3=(.056*np.tanh((e3-40*np.sign(np.cos(x)))/10)+eps*1e6*e3)*100
p3_3=(.056*np.tanh((-e3-40*np.sign(-np.cos(x)))/10)-eps*1e6*e3)*100
p1_3=np.r_[p3_3[200:400],p2_3[200:]]
d2_3=8000*Q*((p2_3*.01)**2-.056**2)
d3_3=8000*Q*((p3_3*.01)**2-.056**2)
d1_3=np.r_[d3_3[200:400],d2_3[200:]]
i2_3=A*np.gradient(p2_3*.01,t);i3_3=A*np.gradient(p3_3*.01,t);i1_3=np.r_[i3_3[200:400],i2_3[200:]]
cols3='Time [s]\tV+ [V]\tV- [V]\tI1 [A]\tP1 [uC/cm2]\tI2 [A]\tP2 [uC/cm2]\tI3 [A]\tP3 [uC/cm2]\tD1 [nm]\tD2 [nm]\tD3 [nm]\n'
dat('PZM','3Loop','Hysteresis Frequency [Hz]: 100\nHysteresis Amplitude [V]: 880\n'+cols3+table(np.c_[t,vp3,vm3,i1_3,p1_3,i2_3,p2_3,i3_3,p3_3,d1_3,d2_3,d3_3]))



