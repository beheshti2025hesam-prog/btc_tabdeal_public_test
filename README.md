# HES Trade Agent

**Owner:** Seyed Hesameddin Beheshti Shirazi

## Language

- Default application language: **English**
- Supported localization architecture: **English (en)** and **Persian (fa)**
- Additional languages can be added without changing the application core.
- UI localization is designed to support LTR/RTL presentation where applicable.

## Current data-collection component

This repository contains the first Tabdeal BTC/USDT futures market-data collector used by the **HES Trade Agent** project.

- does NOT use Binance
- does NOT require a Tabdeal API key
- does NOT access account balances
- does NOT place orders
- does NOT trade

It collects public Tabdeal BTC_USDT futures trade data for the Data Foundation phase.

## Ownership / attribution

**HES Trade Agent**  
**Owner: Seyed Hesameddin Beheshti Shirazi**

## Product delivery target — cross-platform standalone application

The final HES Trade Agent product includes installable Windows, macOS and Android clients. The current Python dashboard remains the shared UI foundation; the native clients connect to one Mother Agent backend through a separately authenticated HTTPS gateway. The current tailnet-only dashboard is not the final end-user access model.

The cross-platform client is under development in **apps/hes-client**. It is a Tauri 2 proof of concept, not a released application. No public gateway, production installer, APK, or deployment is claimed yet.

Architecture and acceptance contract: **docs/architecture/HES_CROSS_PLATFORM_STANDALONE_APPLICATION_V1.md**.
