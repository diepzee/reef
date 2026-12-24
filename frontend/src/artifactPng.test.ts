/** Unit tests for the sizes a picture is drawn at. */

import { expect, test } from "bun:test";

import { pngSize, svgSize } from "./artifactPng";

function root(attributes: string): Element {
  return new DOMParser().parseFromString(
    `<svg xmlns="http://www.w3.org/2000/svg" ${attributes}/>`,
    "image/svg+xml",
  ).documentElement;
}

test("the size comes from the SVG, then its view box, then a usual page", () => {
  expect(svgSize(root('width="300" height="100px"'))).toEqual({ width: 300, height: 100 });
  expect(svgSize(root('width="100%" viewBox="0 0 640 320"'))).toEqual({ width: 640, height: 320 });
  expect(svgSize(root('width="200" viewBox="0 0 100 50"'))).toEqual({ width: 200, height: 100 });
  expect(svgSize(root('height="50" viewBox="0 0 100 50"'))).toEqual({ width: 100, height: 50 });
  for (const odd of ["", 'width="0" height="-3"', 'viewBox="0 0 0 0"', 'viewBox="a b c d"']) {
    expect(svgSize(root(odd))).toEqual({ width: 1200, height: 800 });
  }
});

test("a picture is twice its size, and never more than a browser can draw", () => {
  expect(pngSize({ width: 300, height: 100 })).toEqual({ width: 600, height: 200 });
  for (const huge of [
    { width: 1_000_000, height: 10 },
    { width: 90_000, height: 90_000 },
    { width: 0.001, height: 900_000 },
  ]) {
    const drawn = pngSize(huge);
    expect(Math.max(drawn.width, drawn.height)).toBeLessThanOrEqual(8_000);
    expect(drawn.width * drawn.height).toBeLessThanOrEqual(16_000_000);
    expect(Math.min(drawn.width, drawn.height)).toBeGreaterThanOrEqual(1);
  }
});
