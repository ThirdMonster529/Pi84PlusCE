"""Bounded, non-executable graph expression language; all math stays on Pi."""
import ast
import math
import operator
import struct

N=151
SPAN_MIN,SPAN_MAX=100,1000000
CENTER_MAX=10000000
OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}
FUN={n:getattr(math,n) for n in ("sin","cos","tan","sqrt","log","log10","exp","asin","acos","atan","floor","ceil")}
FUN["abs"]=abs

def bounded(value):
    if not math.isfinite(value) or abs(value)>1e12:raise ValueError("Outside graph range.")
    return value

def power(a,b):
    if abs(b)>32:raise ValueError("Exponent too large.")
    return bounded(math.pow(a,b))

def compile_expression(source):
    if not 1<=len(source)<=100:raise ValueError("Expression length.")
    source=source.strip()
    if source.lower().startswith("y="):source=source[2:].strip()
    tree=ast.parse(source.replace("^","**"),mode="eval")
    if sum(1 for _ in ast.walk(tree))>60:raise ValueError("Expression too complex.")
    def compile_node(node):
        if isinstance(node,ast.Constant) and type(node.value) in (int,float):
            value=bounded(float(node.value));return lambda x:value
        if isinstance(node,ast.Name) and node.id in ("x","pi","e"):
            return (lambda x:x) if node.id=="x" else (lambda x:math.pi) if node.id=="pi" else (lambda x:math.e)
        if isinstance(node,ast.UnaryOp) and type(node.op) in (ast.UAdd,ast.USub):
            v=compile_node(node.operand); sign=-1 if isinstance(node.op,ast.USub) else 1
            return lambda x:sign*v(x)
        if isinstance(node,ast.BinOp) and type(node.op) in (*OPS,ast.Pow):
            a,b=compile_node(node.left),compile_node(node.right)
            op=power if isinstance(node.op,ast.Pow) else OPS[type(node.op)]
            return lambda x:bounded(op(a(x),b(x)))
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in FUN and len(node.args)==1 and not node.keywords:
            fn,arg=FUN[node.func.id],compile_node(node.args[0]);return lambda x:bounded(fn(arg(x)))
        raise ValueError("Unsupported graph expression.")
    return compile_node(tree.body)

def render(raw,cancel):
    if not 13<=len(raw)<=112:raise ValueError("Invalid graph request.")
    cx,cy,span=struct.unpack_from("<iii",raw)
    if abs(cx)>CENTER_MAX or abs(cy)>CENTER_MAX or not SPAN_MIN<=span<=SPAN_MAX:raise ValueError("Graph range.")
    try:
        sources=raw[12:].decode("ascii").split(";")
        if not 1<=len(sources)<=2:raise ValueError("At most two equations.")
        funcs=[compile_expression(s) for s in sources]
    except (SyntaxError,OverflowError,RecursionError,UnicodeError) as exc:raise ValueError("Invalid graph expression.") from exc
    def screen_y(y):
        p=round(79.5-(y-cy/1000)*79.5/(span/1000))
        return p if 0<=p<=159 else 255
    xaxis=screen_y(0);yaxis=round((1-cx/span)*75)
    data=bytearray([len(funcs),xaxis,yaxis if 0<=yaxis<N else 255])
    for fn in funcs:
        prev=None
        for i in range(N):
            if cancel.is_set(): return None
            x=(cx+(i-75)*span/75)/1000
            try:
                y=screen_y(fn(x))
                # Break a segment through an asymptote/undefined midpoint.
                if prev is not None and prev!=255 and y!=255:
                    mid=screen_y(fn(x-span/150000))
                    if mid==255 or abs(mid-(y+prev)/2)>20:y=255
            except (ArithmeticError,ValueError):y=255
            data.append(y);prev=y
    return bytes(data)
