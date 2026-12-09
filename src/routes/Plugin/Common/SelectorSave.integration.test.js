/*
 * Licensed to the Apache Software Foundation (ASF) under one or more
 * contributor license agreements.  See the NOTICE file distributed with
 * this work for additional information regarding copyright ownership.
 * The ASF licenses this file to You under the Apache License, Version 2.0
 * (the "License"); you may not use this file except in compliance with
 * the License.  You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

import "regenerator-runtime/runtime";
import React from "react";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { createMemoryHistory } from "history";
import { Provider } from "react-redux";
import common from "../../../models/common";
import discovery from "../../../models/discovery";
import pluginHandle from "../../../models/pluginHandle";
import shenyuDict from "../../../models/shenyuDict";
import createApp from "../../../runtime/createApp";
import { ConnectedRouter, Route } from "../../../runtime/router";
import { initIntl } from "../../../utils/IntlUtils";
import fetch from "../../../utils/fetch";
import createLoading from "../../../utils/loading";
import { message } from "../../../components/ui/feedback";

// The current Jest transform skips TypeScript; keep the production default.
jest.mock("../../../components/_utils/utils", () => ({
  defaultNamespaceId: "649330b6-c2d7-4edc-be8e-8a54df9eb385",
}));
jest.mock("../../../utils/fetch", () => jest.fn());

const namespaceId = "orders";
const pluginId = "16";
const selectorId = "selector-1";
const initialName = "Legacy orders";
const nextName = "Archived orders";
const rejection = "Selector update rejected";
const condition = {
  paramType: "uri",
  operator: "pathPattern",
  paramName: "/",
  paramValue: "/legacy-orders/**",
};
const original = {
  id: selectorId,
  pluginId,
  namespaceId,
  name: initialName,
  type: 1,
  matchMode: 0,
  sort: 7,
  continued: true,
  logged: false,
  enabled: true,
  matchRestful: true,
  selectorConditions: [condition],
};

function admin(data, code = 200) {
  const body = JSON.stringify({
    code,
    data,
    message: code === 200 ? "" : rejection,
  });
  return Promise.resolve({ status: 200, json: async () => JSON.parse(body) });
}

function mount({ accept, waitForSave = Promise.resolve() }) {
  let stored = { ...original };
  const unexpected = [];
  fetch.mockImplementation((input, options) => {
    const { pathname, searchParams } = new URL(input, window.location.href);
    const method = options.method;
    if (method === "PUT" && pathname === `/selector/${selectorId}`) {
      return waitForSave.then(() => {
        if (!accept) return admin(null, 500);
        stored = { ...stored, ...JSON.parse(options.body) };
        return admin(1);
      });
    }
    if (method === "GET") {
      switch (pathname) {
        case "/selector":
          if (searchParams.get("pageSize") === "9999") {
            return admin({ page: { totalCount: 0 }, dataList: [] });
          }
          return admin({
            page: { totalCount: 1 },
            dataList: [{ ...stored, selectorConditions: null }],
          });
        case "/namespace-plugin":
          return admin({
            dataList: [
              { pluginId, name: "redirect", enabled: true, config: "{}" },
            ],
          });
        case "/namespace-plugin/listByNamespace":
          return admin([]);
        case `/selector/${selectorId}`:
          return admin({ ...stored });
        case "/rule":
          return admin({ page: { totalCount: 0 }, dataList: [] });
        case "/shenyu-dict/all/operator":
          return admin([
            {
              id: "operator",
              dictValue: "pathPattern",
              dictName: "Path pattern",
            },
          ]);
        case "/shenyu-dict/all/matchMode":
          return admin([{ id: "match-mode", dictValue: "0", dictName: "And" }]);
        case "/shenyu-dict/all/paramType":
          return admin([
            { id: "parameter-type", dictValue: "uri", dictName: "URI" },
          ]);
        case "/shenyu-dict/all/discoveryMode":
        case "/discovery/typeEnums":
        case `/plugin-handle/all/${pluginId}/1`:
          return admin([]);
        case "/matching-conditions":
          return admin({
            version: "1",
            sources: [
              {
                id: "uri",
                paramNameRequired: false,
                displayKey: "matching.condition.source.uri.display",
                operatorIds: ["pathPattern"],
              },
            ],
            operators: [
              {
                id: "pathPattern",
                displayKey: "matching.condition.operator.pathPattern.display",
              },
            ],
          });
        default:
          break;
      }
    }
    unexpected.push([method, pathname]);
    throw new Error(`Unexpected Dashboard request: ${method} ${pathname}`);
  });

  const history = createMemoryHistory({
    initialEntries: ["/plug/HttpProcess/redirect"],
  });
  const app = createApp({ history });
  app.use(createLoading());
  [common, discovery, pluginHandle].forEach((model) => app.model(model));
  app.model({
    ...shenyuDict,
    state: { ...shenyuDict.state, shenyuDictMap: {} },
  });
  app.model({
    ...globalModel,
    state: {
      ...globalModel.state,
      currentNamespaceId: namespaceId,
      language: "en-US",
      platform: { selectorTypeEnums: [{ code: 1, name: "Custom" }] },
      permissions: { button: [{ perms: "plugin:redirectSelector:edit" }] },
    },
  });
  app.start();
  const store = app._store; // eslint-disable-line no-underscore-dangle
  render(
    <Provider store={store}>
      <ConnectedRouter history={history}>
        <Route exact path="/plug/:index/:id" component={Common} />
      </ConnectedRouter>
    </Provider>,
  );
  return unexpected;
}

function requests(path, method) {
  return fetch.mock.calls.filter(
    ([input, options]) =>
      new URL(input, window.location.href).pathname === path &&
      options.method === method,
  );
}

function expectSelectorPageReads(count) {
  // The copy dialog loads its own unpaginated selector choices.
  const reads = requests("/selector", "GET")
    .map(([input]) => new URL(input, window.location.href).searchParams)
    .filter((query) => query.get("pageSize") !== "9999");
  expect(reads).toHaveLength(count);
  reads.forEach((query) => {
    expect(Object.fromEntries(query)).toMatchObject({
      pluginId,
      namespaceId,
      currentPage: "1",
    });
    expect(query.get("pageSize")).toMatch(/^[1-9]\d*$/);
  });
}

async function editName() {
  const row = (await screen.findByText(initialName)).closest("tr");
  await act(async () => {
    fireEvent.click(within(row).getByRole("button", { name: "Modify" }));
  });
  const dialog = await screen.findByRole("dialog");
  const name = within(dialog).getByPlaceholderText("Name");
  expect(name.value).toBe(initialName);
  expect(within(dialog).getByDisplayValue(condition.paramValue)).toBeTruthy();
  expect(requests(`/selector/${selectorId}`, "GET")).toHaveLength(1);
  await act(async () => {
    fireEvent.change(name, { target: { value: nextName } });
  });
  await act(async () => {
    fireEvent.click(within(dialog).getByRole("button", { name: "Sure" }));
  });
}

function expectOneWrite() {
  const writes = requests(`/selector/${selectorId}`, "PUT");
  expect(writes).toHaveLength(1);
  expect(JSON.parse(writes[0][1].body)).toMatchObject({
    id: selectorId,
    name: nextName,
    pluginId,
    namespaceId,
    type: "1",
    matchMode: "0",
    sort: original.sort,
    continued: original.continued,
    logged: original.logged,
    enabled: original.enabled,
    matchRestful: original.matchRestful,
    selectorConditions: [condition],
  });
}

let Common;
let globalModel;

beforeAll(async () => {
  // These modules read translated menu labels at import time.
  initIntl("en-US");
  ({ default: Common } = await import("./index"));
  ({ default: globalModel } = await import("../../../models/global"));
});

afterEach(() => {
  act(() => message.destroy());
});

it("refreshes the selector list only after saving an edited selector", async () => {
  let finishSave;
  const waitForSave = new Promise((resolve) => {
    finishSave = resolve;
  });
  const unexpected = mount({ accept: true, waitForSave });
  await editName();

  expectOneWrite();
  expectSelectorPageReads(1);
  expect(screen.getByText(initialName)).toBeTruthy();
  expect(screen.getByRole("dialog")).toBeTruthy();

  await act(async () => {
    finishSave();
  });
  await screen.findByText(nextName);
  expect(screen.getByText("Update Success")).toBeTruthy();
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.queryByText(initialName)).toBeNull();
  expectSelectorPageReads(2);
  expectOneWrite();
  expect(unexpected).toEqual([]);
});

it("keeps the selector draft and listed value when Admin rejects the edit", async () => {
  const unexpected = mount({ accept: false });
  await editName();

  await screen.findByText(rejection);
  expect(
    within(screen.getByRole("dialog")).getByPlaceholderText("Name").value,
  ).toBe(nextName);
  expect(screen.getByText(initialName)).toBeTruthy();
  expect(screen.queryByText(nextName)).toBeNull();
  expect(screen.queryByText("Update Success")).toBeNull();
  expectOneWrite();
  expectSelectorPageReads(1);
  expect(unexpected).toEqual([]);
});
