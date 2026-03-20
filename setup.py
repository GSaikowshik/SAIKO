from setuptools import Extension, setup

saiko_engine_extension = Extension(
    name="saiko_engine",
    sources=["saiko_engine.c"],
)

setup(
    name="saiko_engine",
    version="0.1.0",
    description="Boilerplate Python C extension module.",
    ext_modules=[saiko_engine_extension],
)
