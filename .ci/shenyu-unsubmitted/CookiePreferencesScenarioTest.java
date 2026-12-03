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

package org.apache.shenyu.sdk.spring.cookie;

import org.apache.shenyu.registry.api.config.RegisterConfig;
import org.apache.shenyu.sdk.core.ShenyuResponse;
import org.apache.shenyu.sdk.core.client.ShenyuSdkClient;
import org.apache.shenyu.sdk.httpclient.HttpShenyuSdkClient;
import org.apache.shenyu.sdk.okhttp.OkHttpShenyuSdkClient;
import org.apache.shenyu.sdk.spring.EnableShenyuClients;
import org.apache.shenyu.sdk.spring.ShenyuClient;
import org.apache.shenyu.sdk.spring.annotation.CookieValueParameterProcessor;
import org.apache.shenyu.sdk.spring.support.SpringMvcContract;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.MapPropertySource;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.CookieValue;
import org.springframework.web.bind.annotation.GetMapping;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Properties;

import static org.junit.jupiter.api.Assertions.assertEquals;

class CookiePreferencesScenarioTest {

    @ParameterizedTest
    @ValueSource(strings = {"apache", "okhttp"})
    void sendsPreferencesToFlask(final String transport) throws Exception {
        final String address = "127.0.0.1:" + System.getProperty("scenario.port");
        try (ShenyuSdkClient sdk = "apache".equals(transport) ? new HttpShenyuSdkClient() : new OkHttpShenyuSdkClient();
                AnnotationConfigApplicationContext context = new AnnotationConfigApplicationContext()) {
            final RegisterConfig config = new RegisterConfig();
            config.setServerLists(address);
            config.setProps(new Properties());
            sdk.init(config, List.of(), null);
            context.getEnvironment().getPropertySources().addFirst(
                    new MapPropertySource("scenario", Map.of("sdk.cookie.scenario.url", "http://" + address)));
            context.getBeanFactory().registerSingleton("shenyuSdkClient", sdk);
            context.register(ClientConfiguration.class, SpringMvcContract.class, CookieValueParameterProcessor.class);
            context.refresh();
            final PreferencesClient client = context.getBean(PreferencesClient.class);
            final ShenyuResponse both = client.preferences("fr", "dark");
            final ShenyuResponse single = client.locale("en");
            Files.writeString(Path.of("target", "cookies-" + transport + ".txt"),
                    both.getStatus() + " " + both.getBody() + System.lineSeparator()
                            + single.getStatus() + " " + single.getBody() + System.lineSeparator());
            assertEquals(HttpStatus.OK.value(), both.getStatus());
            assertEquals(HttpStatus.OK.value(), single.getStatus());
            assertEquals("en/<missing>", single.getBody());
            assertEquals(System.getProperty("scenario.expected"), both.getBody());
        }
    }

    @Configuration(proxyBeanMethods = false)
    @EnableShenyuClients(basePackageClasses = PreferencesClient.class)
    static class ClientConfiguration {
    }

    @ShenyuClient(name = "preferences-scenario", url = "${sdk.cookie.scenario.url}")
    public interface PreferencesClient {

        @GetMapping("/preferences")
        ShenyuResponse preferences(@CookieValue("locale") String locale, @CookieValue("theme") String theme);

        @GetMapping("/preferences")
        ShenyuResponse locale(@CookieValue("locale") String locale);
    }
}
