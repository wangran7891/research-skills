from packer import *
v=load('fixtures/stack8.json');v['name']='FRESH_STACK10';v['ports']=['A','FINAL','G0','GB','GC','CTRL'];v['devices'] += [dict(name='M8',D='Z',G='CTRL',S='OUT',W_drawn=12,L_drawn=4,NF=1),dict(name='M9',D='FINAL',G='CTRL',S='Z',W_drawn=16,L_drawn=4,NF=1)]
savej('fixtures/fresh10.json',v)
