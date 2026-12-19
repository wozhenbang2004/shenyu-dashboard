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
jest.mock("./components/ApiDebug", () => () => null);

const ApiDoc = ConnectedApiDoc.WrappedComponent;
const orders = { id: "orders", name: "Orders", tagDesc: "Customer orders" };
const inventory = { id: "inventory", name: "Inventory" };
const orderApi = { id: "list", apiPath: "/orders", httpMethod: 0 };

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
  getRootTag.mockResolvedValue({ code: 200, data: [orders, inventory] });
  getTagDetail.mockResolvedValue({ code: 200, data: { ...orders } });
  getApi.mockResolvedValue({ code: 200, data: { dataList: [orderApi] } });
});

it("hides the previous module's actions when the new module's API list fails", async () => {
  render(<ApiDoc dispatch={jest.fn()} />);
  await screen.findByText(/Customer orders/);
  const remove = () =>
    screen.queryByRole("button", { name: "SHENYU.BUTTON.SYSTEM.DELETE" });
  expect(remove()).not.toBeNull();
  getTagDetail.mockResolvedValueOnce({ code: 200, data: inventory });
  getApi.mockResolvedValueOnce({ code: 500, message: "List unavailable" });
  fireEvent.click(screen.getByText("Inventory"));

  await waitFor(() =>
    expect(message.error).toHaveBeenCalledWith("List unavailable"),
  );
  expect(screen.queryByText(/Customer orders/)).toBeNull();
  expect(remove()).toBeNull();

  fireEvent.click(screen.getByText("Orders"));
  await screen.findByText(/Customer orders/);
  expect(remove()).not.toBeNull();
});

it("drops the old API while a different API is loading", async () => {
  const other = { id: "new", apiPath: "/new", httpMethod: 2 };
  getApi.mockResolvedValue({
    code: 200,
    data: { dataList: [orderApi, other] },
  });
  const tree = await expandOrders();
  fireEvent.click(tree.getByText("/orders"));
  await screen.findByText("List orders");

  const finish = delayRequest(getApiDetail);
  fireEvent.click(tree.getByText("/new"));
  expect(screen.queryByText("List orders")).toBeNull();
  finish({ code: 500, message: "API unavailable" });
  await waitFor(() =>
    expect(message.error).toHaveBeenCalledWith("API unavailable"),
  );
  expect(screen.queryByText("List orders")).toBeNull();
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

it("keeps the saved API when its earlier selection request finishes last", async () => {
  const finishSave = delayRequest(updateApi);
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

  fireEvent.click(tree.getByText("Orders"));
  await screen.findByText(/Customer orders/);
  const finishSelection = delayRequest(getApiDetail);
  fireEvent.click(tree.getByText("/orders"));

  getApiDetail.mockResolvedValueOnce({
    code: 200,
    data: { ...orderApi, apiDesc: "Updated orders", document: "{}", tags: [] },
  });
  await act(async () => finishSave({ code: 200, message: "Saved" }));
  await screen.findByText("Updated orders");

  await act(async () =>
    finishSelection({
      code: 200,
      data: { ...orderApi, apiDesc: "List orders", document: "{}", tags: [] },
    }),
  );
  expect(screen.getByText("Updated orders")).not.toBeNull();
});
