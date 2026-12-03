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

package org.apache.shenyu.sdk.spring.query;

import org.apache.catalina.Context;
import org.apache.catalina.startup.Tomcat;
import org.apache.shenyu.registry.api.config.RegisterConfig;
import org.apache.shenyu.sdk.core.ShenyuResponse;
import org.apache.shenyu.sdk.core.client.ShenyuSdkClient;
import org.apache.shenyu.sdk.httpclient.HttpShenyuSdkClient;
import org.apache.shenyu.sdk.okhttp.OkHttpShenyuSdkClient;
import org.apache.shenyu.sdk.spring.EnableShenyuClients;
import org.apache.shenyu.sdk.spring.ShenyuClient;
import org.apache.shenyu.sdk.spring.annotation.RequestParamParameterProcessor;
import org.apache.shenyu.sdk.spring.support.SpringMvcContract;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.MapPropertySource;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.context.support.AnnotationConfigWebApplicationContext;
import org.springframework.web.servlet.DispatcherServlet;
import org.springframework.web.servlet.config.annotation.EnableWebMvc;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Properties;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class RealSpringMvcParamTest {

    @TempDir
    Path serverDirectory;

    @ParameterizedTest
    @ValueSource(strings = {"apache", "okhttp"})
    void appliesTheEndpointDefaultForOmittedValues(final String transport) throws Exception {
        final String variant = System.getProperty("scenario.variant");
        assertTrue("baseline".equals(variant) || "candidate".equals(variant));
        final Tomcat tomcat = new Tomcat();
        tomcat.setBaseDir(serverDirectory.toString());
        tomcat.setPort(0);
        tomcat.getConnector().setProperty("address", "127.0.0.1");
        final Context servletContext = tomcat.addContext("", serverDirectory.toString());
        final AnnotationConfigWebApplicationContext serverContext = new AnnotationConfigWebApplicationContext();
        serverContext.register(MvcConfiguration.class);
        Tomcat.addServlet(servletContext, "mvc", new DispatcherServlet(serverContext)).setLoadOnStartup(1);
        servletContext.addServletMappingDecoded("/", "mvc");
        tomcat.start();
        try (ShenyuSdkClient sdk = "apache".equals(transport) ? new HttpShenyuSdkClient() : new OkHttpShenyuSdkClient();
                AnnotationConfigApplicationContext clientContext = new AnnotationConfigApplicationContext()) {
            final String address = "127.0.0.1:" + tomcat.getConnector().getLocalPort();
            final RegisterConfig config = new RegisterConfig();
            config.setServerLists(address);
            config.setProps(new Properties());
            sdk.init(config, List.of(), null);
            clientContext.getEnvironment().getPropertySources().addFirst(
                    new MapPropertySource("scenario", Map.of("sdk.scenario.url", "http://" + address)));
            clientContext.getBeanFactory().registerSingleton("shenyuSdkClient", sdk);
            clientContext.register(ClientConfiguration.class, SpringMvcContract.class, RequestParamParameterProcessor.class);
            clientContext.refresh();
            final OrdersClient client = clientContext.getBean(OrdersClient.class);
            final ShenyuResponse optional = client.withOptionalLimit(null);
            final ShenyuResponse withDefault = client.withDefaultLimit(null);
            final ShenyuResponse explicit = client.withOptionalLimit(10);
            Files.writeString(Path.of("target", "use-case-" + transport + ".json"), """
                    {"transport":"%s","optionalStatus":%d,"defaultStatus":%d,"explicitStatus":%d,
                    "optionalLimit":%s,"defaultLimit":%s,"explicitLimit":%s}
                    """.formatted(transport, optional.getStatus(), withDefault.getStatus(), explicit.getStatus(),
                    limit(optional), limit(withDefault), limit(explicit)));
            final HttpStatus expected = "candidate".equals(variant) ? HttpStatus.OK : HttpStatus.BAD_REQUEST;
            assertEquals(expected.value(), optional.getStatus());
            assertEquals(expected.value(), withDefault.getStatus());
            assertEquals(HttpStatus.OK.value(), explicit.getStatus());
            assertEquals("10", explicit.getBody());
            if (expected == HttpStatus.OK) {
                assertEquals("25", optional.getBody());
                assertEquals("25", withDefault.getBody());
            }
        } finally {
            tomcat.stop();
            tomcat.destroy();
        }
    }

    private static String limit(final ShenyuResponse response) {
        return HttpStatus.OK.value() == response.getStatus() ? Integer.toString(Integer.parseInt(response.getBody())) : "null";
    }

    @Configuration(proxyBeanMethods = false)
    @EnableWebMvc
    public static class MvcConfiguration {

        @Bean
        OrdersController ordersController() {
            return new OrdersController();
        }
    }

    @RestController
    public static class OrdersController {

        @GetMapping("/orders")
        public String orders(@RequestParam(value = "limit", defaultValue = "25") final int limit) {
            return Integer.toString(limit);
        }
    }

    @Configuration(proxyBeanMethods = false)
    @EnableShenyuClients(basePackageClasses = OrdersClient.class)
    static class ClientConfiguration {
    }

    @ShenyuClient(name = "orders-scenario", url = "${sdk.scenario.url}")
    public interface OrdersClient {

        @GetMapping("/orders")
        ShenyuResponse withOptionalLimit(@RequestParam(value = "limit", required = false) Integer limit);

        @GetMapping("/orders")
        ShenyuResponse withDefaultLimit(@RequestParam(value = "limit", defaultValue = "25") Integer limit);
    }
}
