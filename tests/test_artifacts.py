from __future__ import annotations

from pathlib import Path

from crossgraph.extract.artifacts import extract_artifacts
from crossgraph.extract.base import FileContext
from crossgraph.ids import artifact_id
from crossgraph.models import EdgeKind, NodeKind


def _ctx(root: Path, relative: str, source: str, repo: str = "demo") -> FileContext:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return FileContext(
        repo=repo,
        repo_root=root,
        path=path,
        relative_path=relative.replace("\\", "/"),
        language=None,
        source=source,
        source_bytes=source.encode("utf-8"),
    )


def _coords(result) -> set[str]:
    return {node.qualified_name for node in result.nodes if node.kind == NodeKind.ARTIFACT}


def _edges(result, kind: EdgeKind) -> list:
    return [edge for edge in result.edges if edge.kind == kind]


def test_maven_namespace_parent_properties_bom_and_modules(tmp_path: Path) -> None:
    pom = """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <parent>
    <groupId>com.acme</groupId>
    <artifactId>platform-bom</artifactId>
    <version>1.4.0</version>
  </parent>
  <artifactId>order-service</artifactId>
  <packaging>jar</packaging>
  <properties>
    <dto.version>2.1.0</dto.version>
    <lib.group>${project.groupId}</lib.group>
  </properties>
  <modules>
    <module>api</module>
    <module>worker</module>
  </modules>
  <dependencyManagement>
    <dependencies>
      <dependency>
        <groupId>com.acme</groupId>
        <artifactId>platform-bom</artifactId>
        <version>${project.parent.version}</version>
        <type>pom</type>
        <scope>import</scope>
      </dependency>
    </dependencies>
  </dependencyManagement>
  <dependencies>
    <dependency>
      <groupId>${lib.group}</groupId>
      <artifactId>common-dto</artifactId>
      <version>${dto.version}</version>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-web</artifactId>
    </dependency>
  </dependencies>
</project>
"""
    result = extract_artifacts(_ctx(tmp_path, "pom.xml", pom))
    provided = _edges(result, EdgeKind.PROVIDES_ARTIFACT)
    assert provided
    artifact = next(node for node in result.nodes if node.id == provided[0].dst)
    assert artifact.qualified_name == "maven:com.acme:order-service"
    assert artifact.extra["ecosystem"] == "maven"
    assert artifact.extra["modules"] == ["api", "worker"]

    depends = {
        (edge.dst, edge.extra.get("version"), edge.extra.get("scope"))
        for edge in _edges(result, EdgeKind.DEPENDS_ON_ARTIFACT)
    }
    assert (artifact_id("maven:com.acme:common-dto"), "2.1.0", "compile") in depends
    assert (artifact_id("maven:org.springframework.boot:spring-boot-starter-web"), None, "compile") in depends
    assert (artifact_id("maven:com.acme:platform-bom"), "1.4.0", "parent") in depends

    boms = _edges(result, EdgeKind.IMPORTS_BOM)
    assert any(edge.dst == artifact_id("maven:com.acme:platform-bom") for edge in boms)
    bom_node = next(node for node in result.nodes if node.id == artifact_id("maven:com.acme:platform-bom"))
    assert bom_node.extra.get("is_bom") is True
    assert any(edge.extra.get("scope") == "import" for edge in boms)


def test_maven_bom_packaging_marks_is_bom(tmp_path: Path) -> None:
    pom = """<project>
  <groupId>com.acme</groupId>
  <artifactId>platform-bom</artifactId>
  <version>1.4.0</version>
  <packaging>pom</packaging>
  <dependencyManagement>
    <dependencies>
      <dependency>
        <groupId>com.acme</groupId>
        <artifactId>common-dto</artifactId>
        <version>2.1.0</version>
      </dependency>
    </dependencies>
  </dependencyManagement>
</project>
"""
    result = extract_artifacts(_ctx(tmp_path, "pom.xml", pom))
    node = next(item for item in result.nodes if item.qualified_name == "maven:com.acme:platform-bom")
    assert node.extra["is_bom"] is True
    assert node.extra["packaging"] == "pom"
    # Managed versions are not treated as consumed dependencies.
    assert not _edges(result, EdgeKind.DEPENDS_ON_ARTIFACT)


def test_gradle_groovy_kts_platform_and_version_catalog(tmp_path: Path) -> None:
    (tmp_path / "settings.gradle.kts").write_text('rootProject.name = "billing-service"\n', encoding="utf-8")
    (tmp_path / "gradle").mkdir()
    (tmp_path / "gradle" / "libs.versions.toml").write_text(
        """
[versions]
dto = "2.1.0"
bom = "1.4.0"

[libraries]
acme-common-dto = { module = "com.acme:common-dto", version.ref = "dto" }
acme-platform-bom = { module = "com.acme:platform-bom", version.ref = "bom" }
""",
        encoding="utf-8",
    )
    groovy = """
group = "com.acme"
version = "3.0.0"
dependencies {
    implementation "org.springframework.boot:spring-boot-starter-web:3.3.0"
    api "com.acme:legacy-sdk:1.0.0"
    compileOnly "org.projectlombok:lombok:1.18.32"
    runtimeOnly "org.postgresql:postgresql:42.7.3"
    implementation platform("com.acme:platform-bom:1.4.0")
}
"""
    groovy_result = extract_artifacts(_ctx(tmp_path, "build.gradle", groovy))
    provided = next(
        node for node in groovy_result.nodes if node.qualified_name == "maven:com.acme:billing-service"
    )
    assert provided.extra["version"] == "3.0.0"
    coords = _coords(groovy_result)
    assert "maven:org.springframework.boot:spring-boot-starter-web" in coords
    assert "maven:com.acme:legacy-sdk" in coords
    assert "maven:org.projectlombok:lombok" in coords
    assert "maven:org.postgresql:postgresql" in coords
    assert any(
        edge.dst == artifact_id("maven:com.acme:platform-bom")
        for edge in _edges(groovy_result, EdgeKind.IMPORTS_BOM)
    )

    kts = """
group = "com.acme"
version = "3.0.0"
dependencies {
    implementation(libs.acme.common.dto)
    api(platform(libs.acme.platform.bom))
    runtimeOnly("com.acme:common-dto:2.1.0")
}
"""
    kts_result = extract_artifacts(_ctx(tmp_path, "build.gradle.kts", kts))
    assert "maven:com.acme:common-dto" in _coords(kts_result)
    assert any(
        edge.dst == artifact_id("maven:com.acme:platform-bom")
        for edge in _edges(kts_result, EdgeKind.IMPORTS_BOM)
    )

    catalog_result = extract_artifacts(
        _ctx(tmp_path, "gradle/libs.versions.toml", (tmp_path / "gradle" / "libs.versions.toml").read_text())
    )
    assert "maven:com.acme:common-dto" in _coords(catalog_result)
    catalog_dep = next(
        edge
        for edge in _edges(catalog_result, EdgeKind.DEPENDS_ON_ARTIFACT)
        if edge.dst == artifact_id("maven:com.acme:common-dto")
    )
    assert catalog_dep.extra["version"] == "2.1.0"


def test_npm_package_json_scopes(tmp_path: Path) -> None:
    source = """
{
  "name": "@acme/frontend",
  "version": "0.9.0",
  "dependencies": { "@acme/contracts": "1.2.0", "react": "^18.3.0" },
  "devDependencies": { "typescript": "^5.5.0" },
  "peerDependencies": { "react-dom": "^18.3.0" }
}
"""
    result = extract_artifacts(_ctx(tmp_path, "package.json", source))
    provided = next(node for node in result.nodes if node.qualified_name == "npm:@acme/frontend")
    assert provided.extra["version"] == "0.9.0"
    scopes = {
        (edge.dst, edge.extra.get("scope"))
        for edge in _edges(result, EdgeKind.DEPENDS_ON_ARTIFACT)
    }
    assert (artifact_id("npm:@acme/contracts"), "runtime") in scopes
    assert (artifact_id("npm:react"), "runtime") in scopes
    assert (artifact_id("npm:typescript"), "dev") in scopes
    assert (artifact_id("npm:react-dom"), "peer") in scopes


def test_gomod_require_block_single_and_replace(tmp_path: Path) -> None:
    source = """
module github.com/acme/fulfillment

go 1.22

require github.com/acme/contracts v1.4.0

require (
    github.com/acme/legacy v0.9.0
    github.com/google/uuid v1.6.0 // indirect
)

replace github.com/acme/legacy => github.com/acme/legacy-fork v0.9.1
replace github.com/acme/contracts => ../contracts
"""
    result = extract_artifacts(_ctx(tmp_path, "go.mod", source))
    assert "go:github.com/acme/fulfillment" in _coords(result)
    depends = {
        edge.dst: edge.extra
        for edge in _edges(result, EdgeKind.DEPENDS_ON_ARTIFACT)
    }
    assert artifact_id("go:github.com/acme/contracts") in depends
    assert artifact_id("go:github.com/acme/legacy-fork") in depends
    assert artifact_id("go:github.com/google/uuid") in depends
    assert depends[artifact_id("go:github.com/google/uuid")]["scope"] == "indirect"


def test_pyproject_pep621_and_poetry(tmp_path: Path) -> None:
    pep621 = """
[project]
name = "Acme_Orders"
version = "1.0.0"
dependencies = ["acme-contracts>=1.2", "fastapi>=0.111"]

[project.optional-dependencies]
redis = ["redis>=5"]
"""
    result = extract_artifacts(_ctx(tmp_path, "pyproject.toml", pep621))
    provided = next(node for node in result.nodes if node.kind == NodeKind.ARTIFACT and node.extra.get("version") == "1.0.0")
    assert provided.qualified_name == "pypi:acme-orders"
    coords = _coords(result)
    assert "pypi:acme-contracts" in coords
    assert "pypi:fastapi" in coords
    assert "pypi:redis" in coords

    poetry = """
[tool.poetry]
name = "acme-worker"
version = "0.3.0"

[tool.poetry.dependencies]
python = "^3.12"
acme-contracts = "^1.2"
httpx = { version = "^0.27", optional = true }

[tool.poetry.group.dev.dependencies]
pytest = "^8.0"
"""
    poetry_result = extract_artifacts(_ctx(tmp_path / "poetry", "pyproject.toml", poetry))
    assert "pypi:acme-worker" in _coords(poetry_result)
    assert "pypi:acme-contracts" in _coords(poetry_result)
    assert "pypi:httpx" in _coords(poetry_result)
    assert "pypi:pytest" in _coords(poetry_result)
    assert "pypi:python" not in _coords(poetry_result)


def test_nuget_csproj_central_packages_and_project_reference(tmp_path: Path) -> None:
    contracts = """
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <PackageId>Acme.Contracts</PackageId>
    <Version>1.2.0</Version>
  </PropertyGroup>
</Project>
"""
    api = """
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <AssemblyName>Acme.Api</AssemblyName>
    <Version>2.0.0</Version>
  </PropertyGroup>
  <ItemGroup>
    <PackageReference Include="Acme.Contracts" Version="1.2.0" />
    <PackageReference Include="Newtonsoft.Json" />
    <ProjectReference Include="..\\contracts\\Acme.Contracts.csproj" />
  </ItemGroup>
</Project>
"""
    props = """
<Project>
  <ItemGroup>
    <PackageVersion Include="Newtonsoft.Json" Version="13.0.3" />
  </ItemGroup>
</Project>
"""
    extract_artifacts(_ctx(tmp_path, "contracts/Acme.Contracts.csproj", contracts))
    api_result = extract_artifacts(_ctx(tmp_path, "api/Api.csproj", api))
    provided = next(node for node in api_result.nodes if node.qualified_name == "nuget:Acme.Api")
    assert provided.extra["version"] == "2.0.0"
    depends = {
        (edge.dst, edge.extra.get("scope"), edge.extra.get("version"))
        for edge in _edges(api_result, EdgeKind.DEPENDS_ON_ARTIFACT)
    }
    assert (artifact_id("nuget:Acme.Contracts"), "package", "1.2.0") in depends
    assert (artifact_id("nuget:Newtonsoft.Json"), "package", None) in depends
    assert (artifact_id("nuget:Acme.Contracts"), "project", None) in depends

    props_result = extract_artifacts(_ctx(tmp_path, "Directory.Packages.props", props))
    central = next(
        edge
        for edge in _edges(props_result, EdgeKind.DEPENDS_ON_ARTIFACT)
        if edge.dst == artifact_id("nuget:Newtonsoft.Json")
    )
    assert central.extra["version"] == "13.0.3"
    assert central.extra["scope"] == "central"
