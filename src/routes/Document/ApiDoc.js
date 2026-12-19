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

/* eslint-disable no-unused-expressions */
/* eslint-disable react/jsx-no-constructed-context-values */
import Col from "@douyinfe/semi-ui/lib/es/grid/col";
import Row from "@douyinfe/semi-ui/lib/es/grid/row";
import Card from "@douyinfe/semi-ui/lib/es/card";
import Empty from "@douyinfe/semi-ui/lib/es/empty";
import React, { useEffect, useRef, useState } from "react";
import { connect } from "react-redux";
import { message } from "../../components/ui/feedback";
import {
  getApi,
  getApiDetail,
  deleteApi,
  getTagDetail,
  deleteTag,
  getApiMockRequest,
} from "../../services/api";
import SearchApi from "./components/SearchApi";
import ApiInfo from "./components/ApiInfo";
import TagInfo from "./components/TagInfo";
import ApiContext from "./components/ApiContext";

function ApiDoc({ dispatch }) {
  const [tagDetail, setTagDetail] = useState({});
  const [apiDetail, setApiDetail] = useState({});
  const [apiTab, setApiTab] = useState();
  const [apiData, setApiData] = useState({});
  const [apiMock, setApiMock] = useState({});

  const searchApiRef = useRef();
  const selectionRef = useRef();

  const initData = () => {
    dispatch({
      type: "shenyuDict/fetchByType",
      payload: {
        type: "apidocEnv",
        callBack: (dics) => {
          const envProps = (dics || [])
            .filter((item) => item.enabled)
            .map((item) => ({
              envLabel: item.dictName,
              addressUrl: item.dictValue,
              envDesc: item.desc,
            }));
          setApiData({ envProps });
        },
      },
    });
  };

  const handleSelectNode = async (_, e) => {
    const {
      node: {
        props: { id, isLeaf },
      },
    } = e;
    const selection = { id, isLeaf };
    selectionRef.current = selection;
    const isStale = () => selection !== selectionRef.current;
    setTagDetail((current) => (!isLeaf && current.id === id ? current : {}));
    setApiDetail((current) => (isLeaf && current.id === id ? current : {}));
    if (isLeaf) {
      // drop the previous API's mock first so stale values do not linger
      setApiMock({});
      const { code, message: msg, data } = await getApiDetail(id);
      if (isStale()) {
        return;
      }
      // A save can finish while this selection is still loading.
      if (!selection.saved) {
        if (code !== 200) {
          message.error(msg);
          return;
        }
        setApiDetail(data);
      }

      const {
        code: mockCode,
        message: mockMsg,
        data: mockData,
      } = await getApiMockRequest(id);
      if (isStale()) {
        return;
      }
      if (mockCode !== 200) {
        message.error(mockMsg);
        return;
      }
      setApiMock(mockData);
    } else {
      setApiTab(undefined);
      const { code, message: msg, data } = await getTagDetail(id);
      if (isStale()) {
        return;
      }
      if (code !== 200) {
        message.error(msg);
        return;
      }
      const {
        code: apiCode,
        message: apiMsg,
        data: apiDataRecords,
      } = await getApi(id);
      if (isStale()) {
        return;
      }
      if (apiCode !== 200) {
        message.error(apiMsg);
        return;
      }
      setTagDetail({
        ...data,
        ...selection.saved,
        apiDataList: apiDataRecords.dataList,
      });
    }
  };

  const handleDelete = async () => {
    if (tagDetail.id) {
      const { code, message: msg } = await deleteTag([tagDetail.id]);
      if (code !== 200) {
        message.error(msg);
        return;
      }
      message.success(msg);
      searchApiRef.current?.updateTree(null, "tag");
      setTagDetail({});
    } else if (apiDetail.id) {
      const { code, message: msg } = await deleteApi([apiDetail.id]);
      if (code !== 200) {
        message.error(msg);
        return;
      }
      message.success(msg);
      searchApiRef.current?.updateTree(null, "api");
    }
  };

  const handleUpdate = () => {
    if (tagDetail.id) {
      searchApiRef.current?.addOrUpdateTag(tagDetail);
    }
    if (apiDetail.id) {
      searchApiRef.current?.addOrUpdateApi(apiDetail);
    }
  };

  const handleAfterUpdate = async (data, refType) => {
    const selection = selectionRef.current;
    if (selection?.id !== data.id || selection.isLeaf !== (refType === "api")) {
      return;
    }
    if (refType === "tag") {
      selection.saved = data;
      setTagDetail((current) => ({
        ...(current.id === data.id ? current : tagDetail),
        ...data,
      }));
    } else if (refType === "api") {
      // derived fields (headers/parameters) are parsed server-side: reload the detail
      const { code, message: msg, data: detail } = await getApiDetail(data.id);
      if (selection !== selectionRef.current) {
        return;
      }
      if (code !== 200) {
        message.error(msg);
        return;
      }
      selection.saved = detail;
      setApiDetail(detail);
    }
  };

  useEffect(() => {
    initData();
  }, []);

  return (
    <ApiContext.Provider
      value={{
        apiDetail,
        apiData,
        apiMock,
        tagDetail,
      }}
    >
      <Row gutter={12}>
        <Col span={6}>
          <Card style={{ margin: "24px 0 24px 24px" }}>
            <SearchApi
              onSelect={handleSelectNode}
              ref={searchApiRef}
              afterUpdate={handleAfterUpdate}
            />
          </Card>
        </Col>
        <Col span={18}>
          <Card style={{ margin: "24px 24px 24px 0" }}>
            {tagDetail.id ? (
              <TagInfo
                handleUpdate={handleUpdate}
                handleDelete={handleDelete}
              />
            ) : null}
            {apiDetail.id ? (
              <ApiInfo
                activeTab={apiTab}
                onTabChange={setApiTab}
                handleUpdate={handleUpdate}
                handleDelete={handleDelete}
              />
            ) : null}
            {!tagDetail.id && !apiDetail.id && (
              <Empty description={false} style={{ padding: "160px 0" }} />
            )}
          </Card>
        </Col>
      </Row>
    </ApiContext.Provider>
  );
}

export default connect()(ApiDoc);
