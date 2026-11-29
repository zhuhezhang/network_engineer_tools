# Third-Party Licenses

本项目（MIT）依赖以下第三方库。本仓库源码的 MIT 许可**不改变**这些依赖各自的许可证。分发二进制（如 PyInstaller / Nuitka 打包产物）时，请一并遵守下列依赖的许可义务，并保留其版权与许可声明。

This project (MIT) depends on the following third-party libraries. The MIT license of this repository does **not** relicense those dependencies. When distributing binaries (e.g. PyInstaller / Nuitka builds), comply with each dependency’s license and retain their copyright and license notices.

---

## PySide6 / shiboken6

- License: LGPL (or Qt commercial license, if separately obtained)
- Project: https://www.qt.io/qt-for-python
- Notes: Used as Qt for Python bindings. When bundling into a packaged app under LGPL, typically provide copyright/license notices and allow replacement of the LGPL libraries (see Qt LGPL guidance).

## icmplib

- License: GNU Lesser General Public License v3.0 (LGPLv3)
- Project: https://github.com/ValentinBELYN/icmplib
- Full license text is available with the installed package (`icmplib` distribution metadata) and at: https://www.gnu.org/licenses/lgpl-3.0.html

## charset-normalizer

- License: MIT
- Project: https://github.com/Ousret/charset_normalizer
- Copyright (c) 2025 TAHRI Ahmed R.

```
MIT License

Copyright (c) 2025 TAHRI Ahmed R.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the Software), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED AS IS, WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## Python standard library

本项目还使用 Python 标准库。Python 本身采用 PSF License：https://docs.python.org/3/license.html
