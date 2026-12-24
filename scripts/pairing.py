"""同一自然段中的双语修订共用导航位置，保留每处原始审批键。"""
from collections import defaultdict
import re

SENTENCE = re.compile(r'[。！？!?]+|[.]+(?=\s|$)')
SHARED = re.compile(r'[+−-]?\d+(?:\.\d+)?|[A-Za-z]{2,}')


def link(changes, info):
    en,zh = changes["en"],changes["zh"]
    if not en or not zh:
        return

    def join(left,right,ambiguous=False):
        group=left[0][0]
        for key,*_ in left[1:]+right:
            info.setdefault("groups",{})[key]=group
        if ambiguous:
            info.setdefault("ambiguous",[]).append(group)

    def split(items, by):
        parts=defaultdict(list)
        for item in items:
            parts[by(item)].append(item)
        return parts

    def tokens(item):
        return tuple(tuple(SHARED.findall(s.strip())) for s in item[1:3])

    # 先按修改前后都一致、同段内唯一的数值或术语配对，允许译文换序。
    a,b=split(en,tokens),split(zh,tokens)
    for signature in a:
        if signature in b and any(signature) and len(a[signature])==len(b[signature])==1:
            join(a[signature],b[signature])
            en.remove(a[signature][0])
            zh.remove(b[signature][0])

    # 译文可能把一次替换拆成几段。禁止把相互矛盾的数值代为批准。
    a,b=split(en,lambda x:x[3]),split(zh,lambda x:x[3])
    for sentence in sorted(a.keys() & b.keys()):
        left,right=a[sentence],b[sentence]
        def numbers(items):
            return [x for item in items for side in tokens(item) for x in side if x[-1].isdigit()]
        x,y=numbers(left),numbers(right)
        if x and y and x!=y:
            continue
        join(left,right,ambiguous=len(left)>1 or len(right)>1)
