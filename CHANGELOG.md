## [1.5.0](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/compare/v1.4.0...v1.5.0) (2026-12-21)

### 🚀 Yeni Özellikler (Features)

* **zebra:** add System Manager designer API endpoints ([3d5f30f](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/3d5f30f72434871e9cc2785294433483af18b7c5))
* **zebra:** add Vue 3 visual label designer page and dual canvases ([eae2a03](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/eae2a03feb7e3bb6cc991e19344481e4d1fc627d))
* **zebra:** add ZPL compiler, GFA RLE encoder, and ZPL-to-visual parser ([57e93f7](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/57e93f76ee1b88fcc9473e1065e93219ac70d4b7))
* **zebra:** extend KTA Zebra Templates schema and multi-table data resolver ([2773c38](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/2773c388d4b233be80e7f3837aa86272398c4cdd))
* **zebra:** support shape rotation, reverse text boxes, and vertical alignment ([0853fc2](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/0853fc22ba7a3cb17daa5073985693274184eff7))

### 🐛 Hata Düzeltmeleri (Bug Fixes)

* **zebra:** handle post-chunk busy and transient offline in send_batch ([d758363](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/d758363b07c682e03166f52d92ae6478246761cb))

## [1.4.0](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/compare/v1.3.0...v1.4.0) (2026-12-18)

### 🚀 Yeni Özellikler (Features)

* **zebra:** add batch fail-fast, chunk commits, and paper-change resume ([8b1b527](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/8b1b527aa7b2d2447c3b05cf0128f97308a7e6fc))

## [1.3.0](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/compare/v1.2.2...v1.3.0) (2026-10-27)

### 🚀 Yeni Özellikler (Features)

* **logging:** add configurable module logger with site_config toggle ([42f8cee](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/42f8ceeb3070aadf844d113cef52affac6424259))

## [1.2.2](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/compare/v1.2.1...v1.2.2) (2026-10-27)

### 🐛 Hata Düzeltmeleri (Bug Fixes)

* **deploy:** authenticate git operations with GITHUB_TOKEN ([aab4cd9](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/aab4cd95cba27fbac24281baab51128c515928ec))

## [1.2.1](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/compare/v1.2.0...v1.2.1) (2026-10-27)

### ⚡ Performans İyileştirmeleri (Performance)

* **zebra:** optimize printer socket handling and poll interval ([1898b3c](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/1898b3c017ea06f0371e41f3314f9fc285648d11))

### 🛠️ Refaktör ve Kod Düzenleme (Refactoring)

* **kta_system_utils_maintenance:** replace intrusive monkey-patching for maintenance mode with standard login hook and before_request logic ([46a1dce](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/46a1dce8b0b5b2859116049e33e6a992718b743e))
* transition cache reload logic from sessionStorage to localStorage using daily keys to prevent repeated reloads ([f5a4bb5](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/f5a4bb568729dc6b44f03adb6f42398323b8f87d))

## [1.2.0](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/compare/v1.1.0...v1.2.0) (2026-06-26)

### 🚀 Yeni Özellikler (Features)

* **ci:** configure semantic-release to generate and commit CHANGELOG.md files ([75e2221](https://github.com/KTA-Endustri-Sistemleri/kta_system_utils/commit/75e22212d69f157616ea1e8859d29169baee85d3))
