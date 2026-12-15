// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// The seam: the only place klinecharts is imported. Later tasks re-export their symbols here.
export { dispose as disposeKline, init as initKline } from "klinecharts";
export type { Chart, DeepPartial, Styles, YAxis } from "klinecharts";
export { registerArtsKline } from "./register";
export { registerKeptCanvas } from "./keptCanvas";
export { glPlotReady, registerGlPlot } from "./glPlot";
export { registerFigureSpan, resetFigureSpan } from "./figureSpan";
export { setCrosshairText } from "./crosshairText";
export { registerHeldPicture, resetHeldPicture, setHeldCheck, setHeldOnAdd } from "./heldPicture";
export { registerTickLayers, resetTickLayers } from "./tickLayers";
export { ART_PANE_ID, ART_CANDLES_NAME, CANDLE_PANE_ID, collapseBuiltInPrice, releaseCandleData, seatView, setCandleData, setCandleColors, setCandleStyle, viewOffset, type CandleColors, type CandleStyle, type Ohlc } from "./candles";
export { applyScale, percentBaseFrom, releaseScaleSource, scaleAxisName, type ScaleMode, type ValueAt } from "./scales";
export { exportPanelImage, withExportDpr } from "./export";
export { heldResult, ownArray } from "./bars";
export { followerNudgePx, linkCharts } from "./sync";
export { computeTicks, clockText, type TimeAxisInput, type TimeAxisResult } from "./axisTicks";
export { addTimeBounds, attachTimeAxis, releaseTimeAxis, ART_TIME_AXIS } from "./timeAxis";
export { barSpaceFor, setDateWindow } from "./window";
export { klineStyles } from "./theme";
export { DEFAULT_SHADE_OPACITY, attachBandFill, bandPoints, bandPolygon, bandRuns, hatchSpec, type HatchSpec } from "./bandFill";
export { axisLabelBox, labelValue, priceAxisLabel, stackLabels } from "./axisLabel";
export { ART_GUIDE_LINES_NAME, guideLines, guideYs } from "./guideLines";
export { ART_DRAWING_NAME, drawExisting, registerDrawings, sampleSlope, snapDrawingTimeToBar, type DrawingColors, type DrawOpts, type OverlayHandle, type Sample } from "./drawings";
export { addSeries, refreshSeries, type SeriesHandle, type SeriesKind, type SeriesLook, type SeriesPoint } from "./series";
