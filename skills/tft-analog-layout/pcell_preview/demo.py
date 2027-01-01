import json,argparse
from pathlib import Path
from pcell import *
from verify import verify
from stream import write,read

def examples():
    def d(n,w,D,G,S):return dict(name=n,W=w,L=4,NF=1,D=D,G=G,S=S)
    for w in (8,16):
        yield tft(f'TFT_W{w}',w,4,1,'D','G','S')
        yield tft(f'COMB_W{w*3}_NF3',w*3,4,3,'D','G','S')
        yield parallel(f'PAR_W{w}',[d('M1',w,'D','G','S'),d('M2',w,'D','G','S')])
        yield series(f'SER_W{w}',[d('M1',w,'J1','A','S'),d('M2',w+8,'J2','B','J1'),d('M3',w,'D','C','J2')],['S','J1','J2','D'])
        yield diff_pair(f'DIFF_W{w}',w,'GP','GN','DP','DN','TAIL')
        yield mirror(f'MIRROR_W{w}',w,'REF','OUT','S')
        yield logic_cell(f'INV_W{w}','INV',w,80)
        yield logic_cell(f'NAND_W{w}','NAND',w,80)
    yield abut_row('INV_NAND_ROW',[logic_cell('INV8','INV',8),logic_cell('NAND16','NAND',16)])

def plot(gds,c,report,path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle,Patch
    _,sh=read(gds,c['process']['layers'],expected_dbu=c.get('gds_dbu_um',1));fig,ax=plt.subplots(figsize=(6,6));colors={'SD':'#dc8b29','G':'#317db7','U':'#21a67a','CUT':'#252525'}
    for z in sh:
        x,y,X,Y=z['box'];ax.add_patch(Rectangle((x,y),X-x,Y-y,facecolor=colors[z['layer']],edgecolor=colors[z['layer']],alpha=.65))
    for z in report['metrics']['observed_channels']:
        x,y,X,Y=z['box'];ax.add_patch(Rectangle((x,y),X-x,Y-y,fill=False,edgecolor='black',linewidth=1.3,linestyle='--'))
    for p in c['pins']:
        x,y,X,Y=p['box'];ax.text((x+X)/2,(y+Y)/2,p['net'],ha='center',va='center',fontsize=6,weight='bold',color='#0b1420')
    ax.set_xlim(report['metrics']['bbox'][0]-4,report['metrics']['bbox'][2]+4);ax.set_ylim(report['metrics']['bbox'][1]-4,report['metrics']['bbox'][3]+4);ax.set_aspect('equal');ax.set_xlabel('x (µm)');ax.set_ylabel('y (µm)');ax.set_title(c['name']+'  |  '+report['status']);ax.legend(handles=[Patch(facecolor=v,label=k) for k,v in colors.items()],loc='upper right',fontsize=7);fig.tight_layout();fig.savefig(path,dpi=160);plt.close(fig)

def run(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);summary={}
    for p in examples():
        g,c=p.save(out);v=verify(g,c);(out/(p.name+'.report.json')).write_text(json.dumps(v,indent=2));plot(g,p.contract(),v,out/(p.name+'.png'));summary[p.name]={'status':v['status'],'errors':v['errors']};print(p.name,v['status'],v['errors'])
    (out/'summary.json').write_text(json.dumps(summary,indent=2));return summary
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--out',required=True);args=a.parse_args();s=run(args.out);raise SystemExit(any(v['status']!='PASS' for v in s.values()))
