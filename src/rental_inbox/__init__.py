from importlib.metadata import PackageNotFoundError, version as _pkg_version

try:
    __version__ = _pkg_version("rental-inbox")
except PackageNotFoundError:      # raw checkout without an installed dist
    __version__ = "0+unknown"
