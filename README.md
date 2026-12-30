# scoop-openapi

用一组 Scoop 控制器注解生成 HTTP 路由和 OpenAPI 3.1.2 文档。控制器可以持有服务、数据库连接等依赖。只导出文档时，无需构造控制器或启动 HTTP 服务。

| Cone | 用途 |
| --- | --- |
| [scoop:scoop.openapi](packages/scoop.openapi) | 注解、请求绑定和校验、路由挂载、JSON 文档和 Swagger UI |
| [scoop:scoop-openapi-generator](packages/scoop-openapi-generator) | 使用 Scoop generator 协议实现的外部生成器，安装名为 `scoop.openapi` |

## 快速体验

本仓库使用 Scoop 0.2.0-alpha.1 验证。Windows 上使用 `sco`。在仓库根目录执行以下命令即可运行[用户服务](integration/src/main.scoop)。

```sh
scoop install scoop:scoop-codec-generator
scoop install --path packages/scoop-openapi-generator
scoop run integration --release -- --export-openapi openapi.json
scoop run integration --release
```

服务监听本机 8080 端口。[接口文档](http://127.0.0.1:8080/docs)使用 Swagger UI，[JSON 文档](http://127.0.0.1:8080/openapi.json)与离线导出共用同一份定义。

```sh
curl http://127.0.0.1:8080/users/1
curl 'http://127.0.0.1:8080/users?page=2&keyword=Ada'
curl -i http://127.0.0.1:8080/users -H 'Content-Type: application/json' -d '{"display_name":"Lin"}'
```

## 在自己的项目中使用

从 registry 安装两个生成器。在构建机和 CI 中也要完成这一步。

```sh
scoop install scoop:scoop-openapi-generator
scoop install scoop:scoop-codec-generator
scoop install --list
```

在应用的 `Cone.toml` 中添加依赖。示例中的事件循环和文件写入还分别使用 `scoop.asyncio` 和 `scoop.platform`。

```toml
[dependencies]
"scoop:scoop.openapi" = "0.2.0"
"scoop:scoop.http.server" = "0.2.0"
```

为返回的 DTO 提供 `ValueEncoder`，为 JSON 请求体和查询对象提供 `ValueDecoder`。这里用 `scoop.codec` 生成实现。框架生成器负责实现 `ApiModule<T>.definition()`。

```scoop
import scoop.openapi.*
import scoop.http.server.*

public struct User(val id: Long, val name: String) {
    @GenerateWith("scoop.codec", ["ValueEncoder<User>"])
    public companion object : ValueEncoder<User>
}

@Api(prefix = "/users", tags = ["Users"])
public class UserController(private val name: String) {
    @Get("/{id}")
    @Operation(summary = "Get a user", operationId = "getUser")
    public suspend fun read(@Min(1L) @PathParam id: Long): User = User(id, name)

    @GenerateWith("scoop.openapi", ["ApiModule<UserController>"])
    public companion object : ApiModule<UserController>
}

fun application(): HttpApplication {
    val api = openApi {
        title = "User Service"
        version = "1.0.0"
        register(UserController.Companion, UserController("Ada"))
    }
    return routing {
        api.mount(this)
        get("/openapi.json", api.specHandler())
        get("/docs", api.swaggerUi())
    }
}

fun spec(): String = openApi {
    title = "User Service"
    version = "1.0.0"
    document(UserController.Companion)
}.specJson()
```

`register` 同时加入文档和路由，`document` 只加入文档。可在同一个 `openApi` 块中装配多个模块，重复的操作 ID、路由、歧义路径模板、同名但内容不同的组件会在装配时被拒绝。`server(url)` 可指定一个或多个公开访问地址。若更改文档地址，给 `swaggerUi` 传入对应路径。默认页面从 jsDelivr 加载指定版本的 Swagger UI，关闭远程校验。离线环境可自行部署 UI 并指向 `specHandler()`。

## 操作和参数

控制器可为类或接口。为公开的普通方法或 `suspend` 方法标注 `@Get`、`@Post`、`@Put`、`@Patch`、`@Delete`、`@Head` 或 `@Options`。省略路径时直接使用控制器前缀。`@Operation` 可给出 `summary`、`description`、`deprecated` 和 `operationId`，默认 ID 为方法名。

端点沿用 HTTP 服务端的效应上界，允许抛出异常和读取当前事件循环。类方法的效应通常可以推导。声明接口时需要写出允许的效应，例如 `public fun update(@Body value: Node): Node !{Throw<Throwable>}`。异步端点还可以使用 `Context<EventLoop>`。同时使用同名的请求注解时，可用 `import scoop.openapi.Context as RequestContext` 给注解改名。

| 注解 | 绑定规则 |
| --- | --- |
| `@PathParam` | 必填，名称与路径中的 `{name}` 对应。占位符独占一段，不能有默认值 |
| `@Query`、`@Header`、`@Cookie` | 读取单个标量值，名称默认为参数名。支持自定义名称、描述、可选类型和方法默认值 |
| `@QueryObject` | 用查询解码器读取扁平的标量 DTO，在 OpenAPI 中展开为独立查询参数 |
| `@Body` | 一个必需的 JSON 请求体，使用 `ValueDecoder<T>`。GET 和 HEAD 禁止绑定请求体 |
| `@Context` | 注入 `HttpContext`，不写入 OpenAPI 参数列表 |

标量支持字符串、字符、布尔值及 Scoop 核心整数和浮点类型。布尔值使用 `true` 或 `false`。缺失参数使用声明的默认值，或在可选时传入 `None`。生成器只把能识别的字面量写进文档，依赖其他参数的表达式在调用方法时求值。`@Min`、`@Max`、`@Length`、`@Pattern` 同时写入 Schema 并校验请求值。格式错误、缺少必填参数和校验失败返回 400，超出 HTTP 服务的请求体限制返回 413，错误的 JSON 媒体类型返回 415。

## 响应和 Schema

返回值默认使用 JSON 和 200，`Unit` 默认使用 204 和空响应体。可用 `@Post(status = 201)` 指定状态码。若同一个操作有多种返回状态，在枚举的每个分支上标注 `@Status`。每个状态只能出现一次，分支可以不带值或携带一个值。生成器会分别写入响应文档，并在运行时直接编码相应的负载。

```scoop
public enum Lookup {
    @Status(200) Found(User),
    @Status(404, "User not found") Missing(Problem),
    @Status(403) Forbidden
}
```

[完整 DTO](integration/src/models.scoop) 展示了请求和响应的差异。Schema 通过 `components.schemas` 和 `$ref` 复用，分别使用 `Input` 和 `Output` 后缀。支持记录、递归引用、数组、可选值、普通枚举和嵌套元组。普通枚举沿用 codec 的单键对象表示，位置负载是数组，具名负载是对象。输入必填性取决于构造器默认值、字段声明和 `@Serialize(required = true)`。输出按 `rename`、`ignore`、`emitNull` 和可省略字段的编码规则处理。允许传入 `null` 与允许省略字段分别表达。

`@Schema` 可以设置 `description`、组件 `name`、`format` 和 `example`。字符串示例直接传文本，其余示例传 JSON。手写 codec 若改变默认表示，可用 `@Schema(json = ...)` 指定 JSON Schema 对象。使用者需要保证它与 codec 一致。框架仅执行内置注解约束和类型解码，不提供任意 JSON Schema 的完整运行时校验。

`@Security("bearerAuth")` 声明操作或控制器的认证要求。在 `openApi` 中通过 `bearer()` 或 `securityScheme(name, scheme)` 注册相应方案。**实际身份验证和授权需要由应用的 HTTP 中间件执行。** 示例的删除操作只记录 ID，演示文档声明，不执行任何数据变更。文件上传、流式响应和 SSE 可通过 `scoop.http.server` 单独挂载，当前生成器处理 JSON 接口。

## 开发与发布

在 Python 3.13 的虚拟环境中安装 `openapi-spec-validator==0.7.2`，运行 `bash test.sh`。脚本检查格式，安装生成器，构建工作区并运行 Scoop 测试，再校验离线文档、真实回环 HTTP 响应和编译错误诊断。测试服务使用系统分配的端口。

CI 在 Linux x86_64、Linux arm64、macOS arm64 和 Windows x86_64 上运行测试，并在隔离的 S3 环境中验证两个 Cone 的发布、重试和版本冲突。手动运行 Release 并指定标签会构建候选包。推送 `scoop/scoop.openapi/v0.2.0` 或 `scoop/scoop-openapi-generator/v0.2.0` 格式的标签会发布对应的一个 Cone。正式发布使用仓库变量 `R2_ENDPOINT_URL`、`R2_BUCKET_NAME` 和 Actions 密钥 `R2_ACCESS_KEY_ID`、`R2_SECRET_ACCESS_KEY`。

采用 MIT 或 Apache-2.0 双许可。
