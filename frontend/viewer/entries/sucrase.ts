import { transform } from "sucrase";

(window as unknown as { __reefSucrase: { transform: typeof transform } }).__reefSucrase = {
  transform,
};
