import bpy
from collections import defaultdict


def rgb(hexcode, energy=1):
    def lin(x):
        c = x/255
        return c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4
    return tuple(lin(v)*energy for v in bytes.fromhex(hexcode))+(1,)


def connect(tree, value, socket):
    if isinstance(value, bpy.types.NodeSocket):
        tree.links.new(value, socket)
    elif socket.type=='RGBA' and isinstance(value,(float,int)):
        socket.default_value=(value,value,value,1)
    else:
        socket.default_value=value


def accent(node, color):
    node.use_custom_color=True
    node.color=color
    return node


class Graph:
    def __init__(self,name,params,outputs,description='',tree_type='ShaderNodeTree',prefix='Moli · '):
        self.t=bpy.data.node_groups.new(prefix+name,tree_type)
        self.t.description=description
        self.t.default_group_node_width=255
        self.inputs=params
        self.outputs=outputs
        for direction,items in [('OUTPUT',outputs),('INPUT',params)]:
            for item in items:
                key,kind=item[:2]
                sock=self.t.interface.new_socket(name=key,in_out=direction,socket_type='NodeSocket'+kind)
                if len(item)>2:sock.default_value=item[2]
                if len(item)>4:sock.min_value,sock.max_value=item[3:5]
                if len(item)>5:sock.description=item[5]
        self.starts={}

    @classmethod
    def existing(cls,tree):
        g=cls.__new__(cls)
        g.t=tree
        g.starts={}
        for n in tree.nodes:
            if n.type=='GROUP_INPUT':
                for p in n.outputs:
                    if p.is_linked:g.starts[p.name]=p
        return g

    def named(self,label):
        return next(n for n in self.t.nodes if n.label==label)

    def external(self,name):
        n=self.node('ShaderNodeGroup',name)
        n.node_tree=bpy.data.node_groups[name]
        n.width=208
        accent(n,(.10,.30,.33))
        return n.outputs

    def node(self,kind,label):
        n=self.t.nodes.new(kind)
        n.label=label
        n.select=False
        return n

    def __getitem__(self,k):
        if k not in self.starts:
            n=self.node('NodeGroupInput',k)
            for p in n.outputs:p.hide=p.name!=k
            self.starts[k]=n.outputs[k]
        return self.starts[k]

    def op(self,mode,*values,label=''):
        n=self.node('ShaderNodeMath',label)
        n.operation=mode
        for i,v in enumerate(values):connect(self.t,v,n.inputs[i])
        return n.outputs[0]

    def vec(self,mode,a,b=None,label=''):
        n=self.node('ShaderNodeVectorMath',label)
        n.operation=mode
        connect(self.t,a,n.inputs[0])
        if b is not None:connect(self.t,b,n.inputs[3 if mode=='SCALE' else 1])
        return n.outputs[1 if mode in {'DISTANCE','DOT_PRODUCT','LENGTH'} else 0]

    def xy(self,uv):
        n=self.node('ShaderNodeSeparateXYZ','U  /  V')
        connect(self.t,uv,n.inputs[0])
        return n.outputs[0],n.outputs[1]

    def transform(self,uv,center,scale,label=''):
        v=self.vec('SUBTRACT',uv,(*center,0),label='中心')
        return self.vec('MULTIPLY',v,(*scale,0),label=label)

    def dist(self,uv,c,r,label=''):
        return self.vec('LENGTH',self.transform(uv,c,(1/r[0],1/r[1]),label),label=label+' · 半径')

    def add(self,a,b,label=''):return self.op('ADD',a,b,label=label)
    def mul(self,a,b,label=''):return self.op('MULTIPLY',a,b,label=label)
    def prod(self,a,*values):
        for v in values:a=self.mul(a,v)
        return a
    def sub(self,a,b,label=''):return self.op('SUBTRACT',a,b,label=label)
    def abs(self,a,label=''):return self.op('ABSOLUTE',a,label=label)
    def mad(self,a,b,c,label=''):return self.op('MULTIPLY_ADD',a,b,c,label=label)
    def square(self,a):return self.mul(a,a)
    def band(self,value,center,feather,thick=0,label=''):
        d=self.abs(self.sub(value,center))
        return self.map(d,thick,thick+feather,1,0,label)

    def map(self,value,start,end,low=0,high=1,label='',smooth=True):
        n=self.node('ShaderNodeMapRange',label)
        n.clamp=True
        if smooth:n.interpolation_type='SMOOTHSTEP'
        for i,v in enumerate((value,start,end,low,high)):connect(self.t,v,n.inputs[i])
        return n.outputs[0]

    def mix(self,factor,a,b,mode='MIX',label=''):
        n=self.node('ShaderNodeMix',label)
        n.data_type='RGBA'
        n.blend_type=mode
        n.clamp_factor=True
        for i,v in zip([0,6,7],[factor,a,b]):connect(self.t,v,n.inputs[i])
        return n.outputs[2]

    def tint(self,a,b,factor=1,label=''):return self.mix(factor,a,b,'MULTIPLY',label)
    def plus(self,a,b,factor=1,label=''):return self.mix(factor,a,b,'ADD',label)

    def output(self,*values):
        n=self.node('NodeGroupOutput','输出')
        for i,v in enumerate(values):connect(self.t,v,n.inputs[i])
        self.arrange(n)
        return self

    def arrange(self,last):
        # Place each dependency to the left of all its consumers.
        depth={}
        parents=defaultdict(list)
        for link in self.t.links:parents[link.from_node].append(link.to_node)
        def visit(n,col):
            if n in depth and depth[n]>=col:return
            depth[n]=col
            for inp in n.inputs:
                for l in inp.links:visit(l.from_node,col+1)
        visit(last,0)
        for n in self.t.nodes:
            if n.type=='GROUP_INPUT' and parents[n]:
                depth[n]=max(depth[v] for v in parents[n])+1
        assert len(depth)==len(self.t.nodes),[n.name for n in self.t.nodes if n not in depth]
        columns=defaultdict(list)
        for n,level in depth.items():columns[level].append(n)
        x=0
        for col,ns in sorted(columns.items()):
            def target(n):
                ys=[v.location.y for v in parents[n]]
                return sum(ys)/len(ys) if ys else 0
            ns.sort(key=target,reverse=True)
            if col:x-=max(n.width for n in ns)+86
            y=0
            for n in ns:
                n.location=(x,y)
                nr_in=sum(1 for i in n.inputs if i.enabled and not i.hide)
                nr_out=sum(1 for o in n.outputs if o.enabled and not o.hide)
                h=125+26*(nr_in+nr_out)+65*sum(1 for i in n.inputs if i.enabled and not i.is_linked and i.type=='VECTOR')
                if n.type=='VALTORGB':h=325
                if n.type=='GROUP_INPUT':h=115
                y-=h+45
            for n in ns:n.location.y-=y/2
        offset=abs(x)*.5
        for n in self.t.nodes:n.location.x+=offset


def f(name,default=1,low=0,high=1,description=''):
    return (name,'Float',default,low,high,description)


