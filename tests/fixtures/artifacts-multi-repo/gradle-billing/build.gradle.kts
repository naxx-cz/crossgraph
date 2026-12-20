group = "com.acme"
version = "3.0.0"

dependencies {
    implementation(platform("com.acme:platform-bom:1.4.0"))
    implementation(libs.acme.common.dto)
    implementation("org.springframework.boot:spring-boot-starter-web:3.3.0")
}
