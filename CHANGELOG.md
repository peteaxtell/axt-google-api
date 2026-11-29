# CHANGELOG

<!-- version list -->

## v1.1.0 (2026-11-29)

### Chores

- Enable ruff formatting on save and pre-commit
  ([`37dfee3`](https://github.com/peteaxtell/axt-google-api/commit/37dfee357fc960625386d109c1a89e5bbe7dea26))

### Continuous Integration

- Run ty and pytest before commit and during build
  ([`046059c`](https://github.com/peteaxtell/axt-google-api/commit/046059cd44f48dab628d52860991938dc454d2b8))

### Features

- Add custom error to handle 404 response from google api
  ([`319735f`](https://github.com/peteaxtell/axt-google-api/commit/319735fea7b8aad68e2bc122d7dc822bf8169831))

- Add retry if request fails due to rate limiting
  ([`f19d0ef`](https://github.com/peteaxtell/axt-google-api/commit/f19d0efc1df66ac92940f70b79ac75994331b3a3))

- Exclude emails from history that were deleted
  ([`387c576`](https://github.com/peteaxtell/axt-google-api/commit/387c5767523bc23f77f2b10cd25feb93429c6c03))

### Refactoring

- Add custom exceptions and clean up retries
  ([`ec7fbab`](https://github.com/peteaxtell/axt-google-api/commit/ec7fbab3f2f6afb85319e28c6119ab0e626f0a4a))


## v1.0.1 (2026-11-19)

### Bug Fixes

- Widen minimum supported python version
  ([`5bfbe95`](https://github.com/peteaxtell/axt-google-api/commit/5bfbe95b14e05e24e3d248164c2220f07cc49ed8))

### Chores

- Widen minimum supported python version
  ([`c55bcd7`](https://github.com/peteaxtell/axt-google-api/commit/c55bcd7e632b1fcb8f186f4eccb6db333ef842fb))


## v1.0.0 (2026-11-17)

- Initial Release
