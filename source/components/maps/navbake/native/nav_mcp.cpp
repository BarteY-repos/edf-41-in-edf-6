#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <cmath>
#include <algorithm>
#include <vector>

struct Point { double x,y; };
struct Wall { Point a,b; };
struct Error{};
using namespace std;

static PyObject *search(PyObject*, PyObject* args) {
    double ax,ay,bx,by,h;
    PyObject *hypot_fn;
    Py_buffer buf;
    if(!PyArg_ParseTuple(args,"dddddy*O",&ax,&ay,&bx,&by,&h,&buf,&hypot_fn))return nullptr;
    if(buf.len%sizeof(Wall)!=0){ PyBuffer_Release(&buf);PyErr_SetString(PyExc_ValueError,"Invalid wall buffer");return nullptr; }
    try{
        vector<Wall> walls(buf.len/sizeof(Wall));
        if(buf.len)memcpy(walls.data(),buf.buf,buf.len);
        PyBuffer_Release(&buf);
        auto norm=[&](Point p){
            PyObject *a=PyFloat_FromDouble(p.x),*b=PyFloat_FromDouble(p.y);
            if(!a||!b){Py_XDECREF(a);Py_XDECREF(b);throw Error{};}
            PyObject *argv[]={a,b};
            PyObject *res=PyObject_Vectorcall(hypot_fn,argv,2,nullptr);
            Py_DECREF(a);Py_DECREF(b);
            if(!res)throw Error{};
            double v=PyFloat_AsDouble(res);
            Py_DECREF(res);
            if(PyErr_Occurred())throw Error{};
            return v;
        };
        auto at=[&](double t){
            double x=ax+(bx-ax)*t,y=ay+(by-ay)*t;
            double low=h*h;
            Point closest{};
            bool found=false,tie=false;
            auto delta=[&](const Wall& w){
                double dx=w.b.x-w.a.x,dy=w.b.y-w.a.y;
                double u=x-w.a.x,v=y-w.a.y;
                double den=dx*dx+dy*dy;
                if(den<=1.e-12)return Point{u,v};
                double r=max(0.,min(1.,(u*dx+v*dy)/den));
                return Point{x-(w.a.x+dx*r),y-(w.a.y+dy*r)};
            };
            for(const auto& w:walls){
                auto p=delta(w);
                double l=p.x*p.x+p.y*p.y;
                if(l<low){
                    tie=(low-l)<=1.e-13*low;
                    low=l;closest=p;found=true;
                }else if(l-low<=1.e-13*low)tie=true;
            }
            if(low==0.&&found&&closest.x==0.&&closest.y==0.)return 0.;
            if(!tie)return found?min(h,norm(closest)):h;
            double best=h;
            for(const auto& w:walls){
                auto p=delta(w);
                if(p.x*p.x+p.y*p.y<=low*(1.+1.e-12))best=min(best,norm(p));
            }
            return best;
        };
        double half=at(.5),first=at(0.),last=at(1.);
        if(max({half,first,last})>=h-1.e-7){
            double t=half>=h-1.e-7?.5:(first>=h-1.e-7?0.:1.);
            return Py_BuildValue("(ddd)",t,h,first);
        }
        double y[129];
        for(int i=0;i<129;i++)y[i]=at(i/128.);
        double bt=0.,bc=y[0];
        auto keep=[&](double t,double c){
            if(c>bc+1.e-10||(abs(c-bc)<=1.e-10&&t<bt)){bt=t;bc=c;}
        };
        keep(1.,y[128]);
        double phi=(sqrt(5.)-1.)*.5;
        for(int i=1;i<128;i++)if(y[i]>=y[i-1]&&y[i]>=y[i+1]){
            double lo=(i-1)/128.,hi=(i+1)/128.;
            double a=hi-phi*(hi-lo),b=lo+phi*(hi-lo),u=at(a),v=at(b);
            for(int j=0;j<42;j++){
                if(u<v){lo=a;a=b;u=v;b=lo+phi*(hi-lo);v=at(b);}
                else {hi=b;b=a;v=u;a=hi-phi*(hi-lo);u=at(a);}
            }
            if(u>=v)keep(a,u);else keep(b,v);
        }
        return Py_BuildValue("(ddd)",bt,min(h,bc),first);
    }catch(const Error&){return nullptr;}
    catch(...){if(buf.obj)PyBuffer_Release(&buf);return PyErr_NoMemory();}
}
static PyMethodDef methods[]={{"search",search,METH_VARARGS,nullptr},{nullptr}};
static PyModuleDef mod={PyModuleDef_HEAD_INIT,"nav_mcp",nullptr,-1,methods};
PyMODINIT_FUNC PyInit_nav_mcp(){return PyModule_Create(&mod);}

