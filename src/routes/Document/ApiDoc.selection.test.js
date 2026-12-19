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

import React from "react";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { message } from "../../components/ui/feedback";
import {
  getApi,
  getApiDetail,
  getApiMockRequest,
  getRootTag,
  getTagDetail,
  addTag,
  updateTag,
  updateApi,
} from "../../services/api";
import ConnectedApiDoc from "./ApiDoc";

jest.mock("../../components/ui/feedback", () => ({
  message: { error: jest.fn(), success: jest.fn() },
}));
jest.mock("../../services/api", () => ({
  getApi: jest.fn(),
  getApiDetail: jest.fn(),
  getApiMockRequest: jest.fn(),
  getRootTag: jest.fn(),
  getTagDetail: jest.fn(),
  addTag: jest.fn(),
  updateTag: jest.fn(),
  updateApi: jest.fn(),
}));
jest.mock("../../utils/IntlUtils", () => ({ getIntlContent: (key) => key }));
jest.mock(
  "../../utils/AuthButton",
  () =>
    ({ children }) =>
      children,
);

const ApiDoc = ConnectedApiDoc.WrappedComponent;
const orders = { id: "orders", name: "Orders", tagDesc: "Customer orders" };
const inventory = { id: "inventory", name: "Inventory" };
const orderApi = { id: "list", apiPath: "/orders", httpMethod: 0 };
const other = { id: "new", apiPath: "/new", httpMethod: 2 };

function delayRequest(request) {
  let finish;
  request.mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  return finish;
}

async function expandOrders() {
  getApiDetail.mockResolvedValueOnce({
    code: 200,
    data: {
      ...orderApi,
      apiDesc: "List orders",
      document: "{}",
      tags: [],
      contextPath: "/orders",
      consume: "*/*",
      produce: "*/*",
      version: "1.0.0",
      rpcType: "http",
      state: 1,
      apiOwner: "owner",
      apiSource: 2,
    },
  });
  getApiMockRequest.mockResolvedValue({ code: 200, data: {} });
  render(<ApiDoc dispatch={jest.fn()} />);
  await screen.findByText(/Customer orders/);
  const tree = within(screen.getByRole("tree"));
  const root = tree.getByText("Orders").closest('[role="treeitem"]');
  fireEvent.click(within(root).getByRole("button"));
  await tree.findByText("/orders");
  return tree;
}

beforeEach(() => {
  jest.resetAllMocks();
  getRootTag.mockResolvedValue({ code: 200, data: [orders, inventory] });
  getTagDetail.mockResolvedValue({ code: 200, data: { ...orders } });
  getApi.mockResolvedValue({
    code: 200,
    data: { dataList: [orderApi, other] },
  });
});

function detailActions() {
  return screen.queryAllByRole("button", {
    name: /SHENYU\.BUTTON\.SYSTEM\.(EDIT|DELETE)$/,
  });
}

it("hides the previous module while the new API list loads and after it fails", async () => {
  render(<ApiDoc dispatch={jest.fn()} />);
  await screen.findByText(/Customer orders/);
  expect(detailActions()).toHaveLength(2);
  getTagDetail.mockResolvedValueOnce({ code: 200, data: inventory });
  const finishList = delayRequest(getApi);
  fireEvent.click(screen.getByText("Inventory"));
  expect(screen.queryByText(/Customer orders/)).toBeNull();
  expect(detailActions()).toHaveLength(0);

  await waitFor(() => expect(getApi).toHaveBeenCalledWith(inventory.id));
  finishList({ code: 500, message: "List unavailable" });
  await waitFor(() =>
    expect(message.error).toHaveBeenCalledWith("List unavailable"),
  );
  expect(screen.queryByText(/Customer orders/)).toBeNull();
  expect(detailActions()).toHaveLength(0);

  fireEvent.click(screen.getByText("Orders"));
  await screen.findByText(/Customer orders/);
  expect(detailActions()).toHaveLength(2);
});

it("keeps the current API on a failed refresh and updates it on retry", async () => {
  const tree = await expandOrders();
  fireEvent.click(tree.getByText("/orders"));
  await screen.findByText("List orders");

  const finish = delayRequest(getApiDetail);
  fireEvent.click(tree.getByText("/orders"));
  expect(screen.getByText("List orders")).toBeTruthy();
  finish({ code: 500, message: "Refresh failed" });
  await waitFor(() =>
    expect(message.error).toHaveBeenCalledWith("Refresh failed"),
  );
  expect(screen.getByText("List orders")).toBeTruthy();

  getApiDetail.mockResolvedValueOnce(apiResponse("Revised orders"));
  fireEvent.click(tree.getByText("/orders"));
  await screen.findByText("Revised orders");
});

it("keeps the debug tab but replaces the form when switching APIs", async () => {
  const tree = await expandOrders();
  getApiMockRequest.mockResolvedValueOnce({
    code: 200,
    data: { url: "/orders?limit=5" },
  });
  fireEvent.click(tree.getByText("/orders"));
  const debug = { name: /INTERFACE\.DEBUG$/ };
  fireEvent.click(await screen.findByRole("tab", debug));
  await screen.findByDisplayValue("/orders?limit=5");
  const send = "SHENYU.DOCUMENT.APIDOC.INFO.SEND.REQUEST";
  expect(screen.getByText(send)).toBeTruthy();

  const finish = delayRequest(getApiDetail);
  fireEvent.click(tree.getByText("/new"));
  expect(screen.queryByDisplayValue("/orders?limit=5")).toBeNull();
  expect(screen.queryByText(send)).toBeNull();
  expect(detailActions()).toHaveLength(0);

  await act(async () => finish(apiResponse("Create order", other)));
  expect(screen.getByRole("tab", debug).getAttribute("aria-selected")).toBe(
    "true",
  );
  expect(screen.getByDisplayValue("/new")).toBeTruthy();

  fireEvent.click(tree.getByText("Orders"));
  await screen.findByText(/Customer orders/);
  getApiDetail.mockResolvedValueOnce(apiResponse("List orders"));
  fireEvent.click(tree.getByText("/orders"));
  await screen.findByRole("tab", {
    name: /INTERFACE\.DOCUMENT$/,
    selected: true,
  });
});

it("drops the old API while a different API is loading", async () => {
  const tree = await expandOrders();
  fireEvent.click(tree.getByText("/orders"));
  await screen.findByText("List orders");

  const finish = delayRequest(getApiDetail);
  fireEvent.click(tree.getByText("/new"));
  expect(screen.queryByText("List orders")).toBeNull();
  expect(detailActions()).toHaveLength(0);
  finish({ code: 500, message: "API unavailable" });
  await waitFor(() =>
    expect(message.error).toHaveBeenCalledWith("API unavailable"),
  );
  expect(screen.queryByText("List orders")).toBeNull();
  expect(detailActions()).toHaveLength(0);
});

async function selectApiDuringSave(button, save) {
  const finishSave = delayRequest(save);
  const tree = await expandOrders();
  fireEvent.click(screen.getByRole("button", { name: button }));
  const dialog = within(
    (await screen.findByText("SHENYU.DOCUMENT.TAG")).closest('[role="dialog"]'),
  );
  await act(async () => {
    fireEvent.change(dialog.getByLabelText("SHENYU.DOCUMENT.TAG.NAME"), {
      target: { value: "Returns" },
    });
    fireEvent.change(dialog.getByLabelText("SHENYU.DOCUMENT.TAG.DESC"), {
      target: { value: "Customer returns" },
    });
  });
  fireEvent.click(dialog.getByRole("button", { name: "SHENYU.COMMON.SURE" }));
  await waitFor(() => expect(save).toHaveBeenCalled());
  fireEvent.click(dialog.getByRole("button", { name: "SHENYU.COMMON.CALCEL" }));
  fireEvent.click(tree.getByText("/orders"));
  await screen.findByText("List orders");
  return () => act(async () => finishSave({ code: 200, message: "Saved" }));
}

it("does not reopen a module when its edit finishes after selecting an API", async () => {
  const finish = await selectApiDuringSave(
    "SHENYU.BUTTON.SYSTEM.EDIT",
    updateTag,
  );
  await finish();
  expect(screen.queryByText(/Customer returns/)).toBeNull();
  expect(
    screen.getAllByRole("button", { name: "SHENYU.BUTTON.SYSTEM.DELETE" }),
  ).toHaveLength(1);
});

it("clears the API when a delayed creation reloads the tree and reselects the first module", async () => {
  const finish = await selectApiDuringSave(
    "SHENYU.DOCUMENT.APIDOC.SEARCH.ADD_ROOT_MODULE",
    addTag,
  );
  getRootTag.mockResolvedValueOnce({
    code: 200,
    data: [orders, inventory, { id: "returns", name: "Returns" }],
  });
  await finish();
  await screen.findByText(/Customer orders/);
  expect(screen.queryByText("List orders")).toBeNull();
});

it.each([
  ["fails", { code: 500, message: "List unavailable" }],
  ["finishes late", { code: 200, data: { dataList: [orderApi] } }],
])(
  "keeps the saved module when its API list %s after reselection",
  async (_, response) => {
    const finishSave = await selectApiDuringSave(
      "SHENYU.BUTTON.SYSTEM.EDIT",
      updateTag,
    );
    const finishList = delayRequest(getApi);
    getApi.mockClear();
    fireEvent.click(within(screen.getByRole("tree")).getByText("Orders"));
    await waitFor(() => expect(getApi).toHaveBeenCalledWith(orders.id));
    await finishSave();
    await act(async () => finishList(response));
    expect(screen.getByText(/Customer returns/)).toBeTruthy();
    expect(screen.getByRole("gridcell", { name: /orders/ })).toBeTruthy();
    expect(screen.queryAllByRole("gridcell", { name: /new/ })).toHaveLength(
      response.code === 200 ? 0 : 1,
    );
  },
);

async function editOrderApi() {
  const finish = delayRequest(updateApi);
  const tree = await expandOrders();
  fireEvent.click(tree.getByText("/orders"));
  await screen.findByText("List orders");
  fireEvent.click(
    screen.getByRole("button", { name: "SHENYU.BUTTON.SYSTEM.EDIT" }),
  );
  const dialog = within(
    (await screen.findByText("SHENYU.DOCUMENT.APIDOC.TITLE")).closest(
      '[role="dialog"]',
    ),
  );
  await act(async () => {
    fireEvent.change(dialog.getByLabelText("SHENYU.DOCUMENT.APIDOC.APIDESC"), {
      target: { value: "Updated orders" },
    });
  });
  fireEvent.click(dialog.getByRole("button", { name: "SHENYU.COMMON.SURE" }));
  await waitFor(() =>
    expect(updateApi).toHaveBeenCalledWith(
      expect.objectContaining({ id: orderApi.id, apiDesc: "Updated orders" }),
    ),
  );
  fireEvent.click(dialog.getByRole("button", { name: "SHENYU.COMMON.CALCEL" }));

  return {
    tree,
    finishSave: () => act(async () => finish({ code: 200, message: "Saved" })),
  };
}

function apiResponse(apiDesc, api = orderApi) {
  return {
    code: 200,
    data: { ...api, apiDesc, document: "{}", tags: [] },
  };
}

it("does not refresh a saved API after switching to another API", async () => {
  const { tree, finishSave } = await editOrderApi();
  getApiDetail.mockResolvedValueOnce(apiResponse("Create order", other));
  fireEvent.click(tree.getByText("/new"));
  await screen.findByText("Create order");
  getApiDetail.mockClear();
  getApiDetail.mockResolvedValue(apiResponse("Updated orders"));
  await finishSave();
  expect(getApiDetail).not.toHaveBeenCalled();
  expect(screen.getByText("Create order")).toBeTruthy();
});

it.each([
  ["succeeds", apiResponse("List orders")],
  ["fails", { code: 500, message: "Old selection failed" }],
])(
  "keeps the saved API when its earlier selection %s last",
  async (_, response) => {
    const { tree, finishSave } = await editOrderApi();
    fireEvent.click(tree.getByText("Orders"));
    await screen.findByText(/Customer orders/);
    const finishSelection = delayRequest(getApiDetail);
    fireEvent.click(tree.getByText("/orders"));
    getApiDetail.mockResolvedValueOnce(apiResponse("Updated orders"));
    await finishSave();
    await screen.findByText("Updated orders");

    getApiMockRequest.mockClear();
    await act(async () => finishSelection(response));
    expect(screen.getByText("Updated orders")).toBeTruthy();
    expect(message.error).not.toHaveBeenCalledWith("Old selection failed");
    expect(getApiMockRequest).toHaveBeenCalledWith(orderApi.id);
  },
);

it.each([
  ["succeeds", apiResponse("Updated orders")],
  ["fails", { code: 500, message: "Old refresh failed" }],
])(
  "ignores a save refresh that %s after leaving and returning to the API",
  async (_, response) => {
    const { tree, finishSave } = await editOrderApi();
    const finishRefresh = delayRequest(getApiDetail);
    getApiDetail.mockClear();
    await finishSave();
    expect(getApiDetail).toHaveBeenCalledWith(orderApi.id);

    fireEvent.click(tree.getByText("Orders"));
    await screen.findByText(/Customer orders/);
    getApiDetail.mockResolvedValueOnce(apiResponse("Latest orders"));
    fireEvent.click(tree.getByText("/orders"));
    await screen.findByText("Latest orders");
    await act(async () => finishRefresh(response));
    expect(screen.getByText("Latest orders")).toBeTruthy();
    expect(message.error).not.toHaveBeenCalledWith("Old refresh failed");
  },
);
