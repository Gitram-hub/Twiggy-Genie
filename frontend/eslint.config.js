import js from "@eslint/js";
import react from "eslint-plugin-react";
import globals from "globals";
export default [
  { ignores: ["dist/**"] },
  {
    files: ["src/**/*.{js,jsx}"],
    languageOptions: {
      globals: globals.browser,
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    plugins: { react },
    rules: { ...js.configs.recommended.rules, "react/jsx-uses-vars": "error" },
  },
];
