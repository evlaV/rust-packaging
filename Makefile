.PHONY: all build install check clean

all: build

check:
	PYTHONPATH=src python -m unittest discover -v -s tests

build: $(SOURCES)
	python -m build --wheel --no-isolation

install: build
	python -m installer --destdir="$(DESTDIR)" dist/*.whl

clean:
	rm -rf build/ dist/
