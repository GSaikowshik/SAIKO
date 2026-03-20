#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stdio.h>

static PyObject *saiko_print_message(PyObject *self, PyObject *args)
{
    const char *message = NULL;

    if (!PyArg_ParseTuple(args, "s", &message)) {
        return NULL;
    }

    printf("%s\n", message);
    fflush(stdout);

    Py_RETURN_NONE;
}

static PyMethodDef SaikoEngineMethods[] = {
    {
        "print_message",
        saiko_print_message,
        METH_VARARGS,
        "Print a message to standard output."
    },
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef saiko_engine_module = {
    PyModuleDef_HEAD_INIT,
    "saiko_engine",
    "Boilerplate C extension module for saiko_engine.",
    -1,
    SaikoEngineMethods
};

PyMODINIT_FUNC PyInit_saiko_engine(void)
{
    return PyModule_Create(&saiko_engine_module);
}
