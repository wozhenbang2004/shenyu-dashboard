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
} from "../../services/api";
import ConnectedApiDoc from "./ApiDoc";

jest.mock("../../components/ui/feedback", () => ({
  message: { error: jest.fn() },
}));
jest.mock("../../services/api", () => ({
  getApi: jest.fn(),
  getApiDetail: jest.fn(),
  getApiMockRequest: jest.fn(),
  getRootTag: jest.fn(),
  getTagDetail: jest.fn(),
}));
jest.mock("../../utils/IntlUtils", () => ({ getIntlContent: (key) => key }));
jest.mock("./components/ApiDebug", () => () => null);

const ApiDoc = ConnectedApiDoc.WrappedComponent;
const orders = { id: "orders", name: "Orders", tagDesc: "Customer orders" };
const inventory = { id: "inventory", name: "Inventory" };
const orderApi = { id: "list", apiPath: "/orders", httpMethod: 0 };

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
  getApiDetail.mockResolvedValueOnce({
    code: 200,
    data: { ...orderApi, apiDesc: "List orders", document: "{}", tags: [] },
  });
  getApiMockRequest.mockResolvedValue({ code: 200, data: {} });
  render(<ApiDoc dispatch={jest.fn()} />);
  await screen.findByText(/Customer orders/);
  const tree = within(screen.getByRole("tree"));
  const root = tree.getByText("Orders").closest('[role="treeitem"]');
  fireEvent.click(within(root).getByRole("button"));
  fireEvent.click(await tree.findByText("/orders"));
  await screen.findByText("List orders");

  let finish;
  getApiDetail.mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  fireEvent.click(tree.getByText("/new"));
  expect(screen.queryByText("List orders")).toBeNull();
  finish({ code: 500, message: "API unavailable" });
  await waitFor(() =>
    expect(message.error).toHaveBeenCalledWith("API unavailable"),
  );
  expect(screen.queryByText("List orders")).toBeNull();
});
