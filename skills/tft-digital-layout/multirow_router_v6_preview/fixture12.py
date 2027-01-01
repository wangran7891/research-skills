from router import *
v=load('fixtures/six_two_rail.json');v['name']='TWELVE_RAIL2';v['tiles']=[]
for i in range(12):
 nand=i%2==1;g='TWO_NAND' if nand else 'TWO_INV';nn={'A':'IN' if i==0 else 'N'+str(i),'Y':'OUT' if i==11 else 'N'+str(i+1),'RA':'S0','RB':'S1'}
 if nand:nn['B']='ENABLE'
 v['tiles'].append(dict(id='Q'+str(i).zfill(2),gds='tiles2/'+g+'.gds',contract='tiles2/'+g+'.json',nets=nn))
v['ports']=['IN','ENABLE','OUT','S0','S1'];v['route_budget']={'side_margin_tracks':6,'corridor_tracks':18};savej('fixtures/twelve_two_rail.json',v)
