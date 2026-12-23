package com.ecomai.platform.catalog.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.catalog.service.CatalogService;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.dto.Requests;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/** 商品目录：型号入库 / 材料检索 / 销售记录。每次调用都会落 product_sync_log。 */
@RestController
@RequestMapping("/api/catalog")
@RequiredArgsConstructor
public class CatalogController {

    private final CatalogService catalogService;

    @OperationLog(value = "同步商品型号", module = "商品目录")
    @PostMapping("/product")
    public Result<Map<String, Object>> product(@Valid @RequestBody Requests.CatalogProduct req) {
        return Result.ok(catalogService.product(req));
    }

    @OperationLog(value = "查询材料", module = "商品目录")
    @PostMapping("/materials")
    public Result<Map<String, Object>> materials(@RequestBody(required = false) Requests.CatalogMaterial req) {
        return Result.ok(catalogService.materials(req == null ? new Requests.CatalogMaterial() : req));
    }

    @OperationLog(value = "查询材料", module = "商品目录")
    @GetMapping("/materials")
    public Result<Map<String, Object>> materials() {
        return Result.ok(catalogService.materials(new Requests.CatalogMaterial()));
    }

    @OperationLog(value = "查询销售记录", module = "商品目录")
    @GetMapping("/sales-logs")
    public Result<Map<String, Object>> salesLogs() {
        return Result.ok(catalogService.salesLogs());
    }
}
