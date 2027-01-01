"""Profile validation and derived physical budgets. No implicit process defaults."""
import json
from pathlib import Path
class Hold(ValueError):pass
_FIELDS={'name','classification','stack','layers','axes','units','dimensions','rules'}
_RULES={'L','W_grid','Wf_max','metal_width','metal_space','gate_overlap_min','via_size','via_space','via_enclosure','via_other_clear','via_channel_clear','channel_clear_strict','min_cuts'}
def validate(profile):
    if isinstance(profile,(str,Path)):profile=json.loads(Path(profile).read_text(encoding='utf-8-sig'))
    if set(profile)!=_FIELDS:raise Hold('Unknown/missing profile field')
    if profile['stack']!='SD_G_U_CUT_no_active_no_ESL' or profile['axes']!={'channel':'Y','rail':'X'} or profile['units']!='integer_um':raise Hold('Only flat synthetic SD/G/U/CUT, Y channel, X rail, integer um')
    if profile['dimensions']!='drawn_only':raise Hold('Only explicit drawn dimensions; no inferred finished dimension')
    if set(profile['layers'])!={'SD','G','U','CUT'} or len({tuple(v) for v in profile['layers'].values()})!=4 or any(len(v)!=2 or any(type(x)!=int or not 0<=x<32768 for x in v) for v in profile['layers'].values()):raise Hold('Layer mapping')
    r=profile['rules']
    legacy=set(r)==_RULES
    mixed=set(r)==(_RULES-{'L'})|{'allowed_drawn_L'}
    if not legacy and not mixed:raise Hold('Provide exactly scalar L OR enumerated allowed_drawn_L, not both or other fields')
    if mixed:
        LS=r['allowed_drawn_L']
        if not isinstance(LS,list) or not 1<=len(LS)<=16 or any(type(q)!=int or not 1<=q<=500 for q in LS) or len(set(LS))!=len(LS) or LS!=sorted(LS):raise Hold('allowed_drawn_L must be sorted unique positive integer drawn lengths')
    if type(r['channel_clear_strict'])!=bool:raise Hold('channel_clear_strict must be explicit boolean')
    if any(type(r[k])!=int or not 1<=r[k]<=500 for k in (_RULES-{'channel_clear_strict','L'})|({'L'} if legacy else set())):raise Hold('Positive integer micrometre rule budget required')
    if not 2<=r['min_cuts']<=8 or r['Wf_max']<max(r['W_grid'],r['metal_width']):raise Hold('Unsupported primitive constraints')
    return profile
def allowed_L(profile):
    r=profile['rules'];return [r['L']] if 'L' in r else list(r['allowed_drawn_L'])
def overlap_for(profile,L):
    r=profile['rules']
    if L not in allowed_L(profile):raise Hold('Drawn L not explicitly allowed')
    return max(r['gate_overlap_min'],max(0,(r['metal_width']-L+1)//2))
def budgets(profile):
    p=validate(profile);r=p['rules'];m=r['metal_width'];s=r['metal_space'];v=r['via_size'];e=r['via_enclosure']
    LL=allowed_L(p);ovs={str(L):overlap_for(p,L) for L in LL};ov=max(ovs.values())
    short=max(m,2*e+v);long=max(m,2*e+r['min_cuts']*v+(r['min_cuts']-1)*r['via_space'])
    margin=max(m,s,short+ov+r['via_other_clear']+v,r['via_channel_clear']+v+short);T=2*margin
    out={'gate_overlap':ov,'electrode_thickness':T,'via_landing_short':short,'via_landing_long':long,'side_bus_width':m,'side_bus_spacing':s,'access_clearance':max(s,r['via_other_clear'],r['via_channel_clear']+int(r['channel_clear_strict']))}
    if 'allowed_drawn_L' in r:out.update(gate_overlap_by_L=ovs,allowed_drawn_L=LL)
    return out
def width(w,p):
    r=p['rules']
    if type(w)!=int or w<r['metal_width'] or w%r['W_grid'] or w>r['Wf_max']:raise Hold('Unsupported drawn finger width')
    return w
def bounds(w):return -(w//2),w-w//2
